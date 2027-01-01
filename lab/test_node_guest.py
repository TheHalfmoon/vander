"""Signed metadata and opt-in Linux guest checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature


@unittest.skipUnless(sys.platform == "linux", "Linux guest dependencies")
class GuestCatalog(unittest.TestCase):
    def setUp(self):
        from . import node_guest as guest
        self.guest = guest
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/"catalog.db"
        store = guest.catalog.Catalog(self.path, guest.PUBLIC, guest.catalog.manifest(), guest.SIGNATURE)
        self.addCleanup(store.close)
        self.db = store.db
        with self.db:
            for runtime in guest.RUNTIMES:
                self.db.execute("INSERT INTO templates(runtime,current,payload) VALUES(?,1,?)",
                                (runtime,guest.catalog._package(runtime,1)[1]))

    def test_unsigned(self):
        with patch.object(self.guest, "SIGNATURE", b"x"*64), self.assertRaises(InvalidSignature):
            self.guest.selected(self.db)

    def test_current(self):
        self.assertEqual(self.guest.selected(self.db), {"node":1, "python3":1})
        with self.db:
            self.db.execute("UPDATE templates SET current=2 WHERE runtime='node'")
        with self.assertRaises(PermissionError):
            self.guest.selected(self.db)

    def test_missing(self):
        self.db.execute("DELETE FROM templates WHERE runtime='python3'")
        with self.assertRaises(PermissionError):
            self.guest.selected(self.db)

    @unittest.skipUnless(os.getenv("VANDER_NODE_GUEST") == "1", "trusted delegated guest fixture")
    def test_live(self):
        def run(source):
            out = subprocess.check_output([
                "systemd-run", "--quiet", "--user", "--scope", "-p", "Delegate=yes", "-p",
                "RuntimeMaxSec=60s", "-p", "TimeoutStopSec=2s", sys.executable, "-B", "-m",
                "lab.node_guest", os.environ["VANDER_CELL_ASSETS"], source], timeout=70)
            return json.loads(out)

        report = run("--drill")
        self.assertTrue(report["corruption_rejected"])
        trials = report["trials"]
        self.assertEqual([t["action"] for t in trials], ["install","upgrade","rollback"])
        self.assertEqual([t["scores"] for t in trials],
                         [dict(node=n,python3=n) for n in (21,42,21)])
        self.assertTrue(all(t["reaped"] and not t["production"] for t in trials))
        self.assertEqual(trials[0]["image_sha256"], trials[2]["image_sha256"])
        self.assertNotEqual(trials[0]["image_sha256"], trials[1]["image_sha256"])
        for runtime in self.guest.RUNTIMES:
            with self.db:
                self.db.execute("UPDATE templates SET current=2,payload=? WHERE runtime=?",
                                (self.guest.catalog._package(runtime,2)[1], runtime))
            self.assertEqual(run(self.path)["scores"],
                             {r:(42 if r==runtime else 21) for r in self.guest.RUNTIMES})
            with self.db:
                self.db.execute("UPDATE templates SET current=1,payload=? WHERE runtime=?",
                                (self.guest.catalog._package(runtime,1)[1], runtime))
