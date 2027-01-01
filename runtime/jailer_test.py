"""Plan invariants, cgroup readback and optional pinned Ubuntu refusal drill."""
from dataclasses import replace
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from .adapter import Launch
from . import jailer


class Contract(unittest.TestCase):
    def setUp(self):
        self.key = Launch("box-1", 2, "12345678-1234-1234-1234-0123456789ab")
        self.plan = jailer.Plan(self.key, 210000, 210000, 8, 0, 1000000, 2000000, 100, 200)

    def test_fixed_argv(self):
        args = self.plan.argv()
        self.assertEqual(args[args.index("--parent-cgroup")+1], "vander/box-1")
        self.assertEqual(args[-3:], ("--", "--api-sock", "/api.socket"))
        self.assertEqual(args[args.index("--cgroup-version")+1], "2")
        self.assertIn("--new-pid-ns", args)
        self.assertFalse(set(args) & {"--cgroup", "--daemonize", "--netns", "--no-seccomp"})
        self.assertEqual(self.plan.limits["io.max"], "8:0 rbps=1000000 wbps=2000000 riops=100 wiops=200")

    def test_reject(self):
        for changes in (dict(uid=0), dict(gid=99999), dict(write_iops=True), dict(read_bps="max"),
                        dict(write_bps=0), dict(major=0), dict(minor=2**20), dict(read_iops=2**32-1)):
            with self.assertRaises(ValueError):
                replace(self.plan, **changes)
        for changes in (dict(identity="../other"), dict(identity="--help"), dict(identity="a"*65),
                        dict(epoch=True), dict(boot="stale")):
            with self.assertRaises(ValueError):
                replace(self.plan, launch=replace(self.key, **changes))

    def test_cgroup_readback(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = Path(tmp)
            for field, value in self.plan.limits.items():
                (scope / field).write_text(value+"\n")
            self.plan._limits(scope)
            for field, value in self.plan.limits.items():
                (scope / field).write_text("max")
                with self.assertRaisesRegex(PermissionError, field):
                    self.plan._limits(scope)
                (scope / field).write_text(value)
            (scope / "io.max").unlink()
            with self.assertRaises(FileNotFoundError):
                self.plan._limits(scope)
            boot = scope / "boot"
            boot.write_text("stale")
            with patch.object(jailer, "BOOT", boot), self.assertRaisesRegex(PermissionError, "reboot"):
                self.plan.verify_scope()

    @unittest.skipUnless(sys.platform=="linux", "Linux credentials")
    def test_no_root(self):
        with patch.object(os, "getresuid", return_value=(1000,1000,0)), self.assertRaises(PermissionError):
            jailer.probe("/unused")

    @unittest.skipUnless(sys.platform=="linux" and os.getenv("VANDER_CELL_ASSETS"), "pinned jailer")
    def test_denied(self):
        report = jailer.probe(os.environ["VANDER_CELL_ASSETS"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["launch"], "HOLD")
        self.assertEqual(report["unprivileged"], "ChangeFileOwner/EPERM")
        self.assertEqual(report["direct_io"], "CgroupFormat")
