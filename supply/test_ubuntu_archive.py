"""Offline structural checks and opt-in replay of the authentic frozen publication."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from . import ubuntu_archive as ua


class Publication(unittest.TestCase):
    def test_duplicates(self):
        with self.assertRaises(ValueError):
            ua.fields("Origin: Ubuntu\nOrigin: Other")
        entry = "Package: linux\nVersion: " + ua.dev_assets.VERSION
        for raw in (entry + "\n\n" + entry, entry + "0", ""):
            with self.assertRaises(ValueError):
                ua.one(raw, "linux")

    def test_members(self):
        for name in ("../bad", "/bad", ".", "..", "a\nabc 1 a"):
            with self.assertRaises(ValueError):
                ua.checksums({"Checksums-Sha256": "abc 1 " + name})

    def test_unreviewed(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "InRelease").write_bytes(b"no signature")
            with self.assertRaisesRegex(ValueError, "unreviewed"):
                ua.indexes(Path(tmp))

    @unittest.skipUnless(os.getenv("VANDER_ARCHIVE") and os.getenv("VANDER_SOURCE_CACHE"),
                         "needs Ubuntu archive and source cache")
    def test_signed_snapshot(self):
        root = Path(os.environ["VANDER_ARCHIVE"])
        cache = Path(os.environ["VANDER_SOURCE_CACHE"])
        proof = json.loads(Path(__file__).with_name("ubuntu-proof.json").read_bytes())
        self.assertEqual(ua.verify(root, cache), proof)
        with patch.object(ua, "KEY", "0"*40), self.assertRaisesRegex(ValueError, "signer"):
            ua.indexes(root)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            for name in ("InRelease", "Sources.xz", "Packages.xz"):
                shutil.copyfile(root / name, copy / name)
            for name in ("Sources.xz", "Packages.xz"):
                (copy / name).write_bytes(b"edited")
                with self.assertRaisesRegex(ValueError, "index mismatch"):
                    ua.indexes(copy)
                shutil.copyfile(root / name, copy / name)
            descriptor = copy / "linux.dsc"
            descriptor.write_bytes(b"x" * (cache / descriptor.name).stat().st_size)
            with self.assertRaisesRegex(ValueError, "content mismatch"):
                ua.verify(copy, copy)
            shutil.copyfile(cache / descriptor.name, descriptor)
            with self.assertRaisesRegex(ValueError, "size or type"):
                ua.verify(copy, copy)
