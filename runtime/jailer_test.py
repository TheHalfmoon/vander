"""Plan invariants, cgroup readback and optional pinned Ubuntu refusal drill."""
from dataclasses import replace
import os
import sqlite3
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

    def test_atomic_principal_reservation_and_restart(self):
        other = replace(self.plan, launch=replace(self.key, identity="box-2"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "host.db"
            ledger = jailer.Reservations(path)
            try:
                for clash in (replace(other, uid=210001), replace(other, gid=210001)):
                    with self.assertRaises(sqlite3.IntegrityError):
                        ledger.reserve(self.plan, clash)
                ledger.reserve(self.plan, replace(other, uid=210001, gid=210001))
                for drift in (dict(uid=220000), dict(read_iops=10), dict(major=9),
                              dict(launch=replace(self.key, epoch=3))):
                    with self.assertRaises(PermissionError):
                        ledger.prepare_once(replace(self.plan, **drift))
                self.assertEqual(ledger.state(self.plan), "RESERVED")
                with patch.object(jailer.Plan, "prepare", side_effect=PermissionError), self.assertRaises(PermissionError):
                    ledger.prepare_once(self.plan)
            finally:
                ledger.db.close()
            ledger = jailer.Reservations(path)
            try:
                self.assertEqual(ledger.state(self.plan), "QUARANTINE")
                with self.assertRaises(PermissionError):
                    ledger.prepare_once(self.plan)
                with self.assertRaises(PermissionError):
                    ledger.confirm_cleanup(self.plan, lambda key: 1)
                with patch.object(jailer.Plan, "verify_removed", side_effect=OSError), self.assertRaises(OSError):
                    ledger.confirm_cleanup(self.plan, lambda key: True)
                self.assertEqual(ledger.state(self.plan), "QUARANTINE")
                with patch.object(jailer.Plan, "verify_removed"):
                    ledger.confirm_cleanup(self.plan, lambda key: key == self.key)
                self.assertEqual(ledger.state(self.plan), "RETIRED")
                with self.assertRaises(sqlite3.IntegrityError):
                    ledger.reserve(replace(self.plan, launch=replace(self.key, identity="box-3")))
            finally:
                ledger.db.close()

    def test_nested_or_frozen_leaf(self):
        with tempfile.TemporaryDirectory() as folder:
            scope = Path(folder)
            good = {"cgroup.stat": "nr_descendants 0\nnr_dying_descendants 0",
                    "cgroup.events": "populated 0\nfrozen 0", "cgroup.freeze": "0",
                    "cgroup.type": "domain", "cgroup.subtree_control": ""}
            for field, value in good.items():
                (scope / field).write_text(value)
            self.plan._leaf(scope, None)
            for field, bad in (("cgroup.stat", "nr_descendants 1\nnr_dying_descendants 0"),
                               ("cgroup.stat", "nr_descendants 0\nnr_dying_descendants 1"),
                               ("cgroup.events", "populated 1\nfrozen 0"), ("cgroup.freeze", "1"),
                               ("cgroup.type", "threaded"), ("cgroup.subtree_control", "cpu")):
                (scope / field).write_text(bad)
                with self.assertRaises(PermissionError):
                    self.plan._leaf(scope, None)
                (scope / field).write_text(good[field])

    def test_worker_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "cgroup.threads").write_text("70\n71\n")
            for tid in (70, 71):
                task = root / "task" / str(tid)
                task.mkdir(parents=True)
                (task / "cgroup").write_text("0::/vander/box-1")
                status = (f"Tgid: 70\nNSpid: {tid} {tid-69}\nUid: 210000 210000 210000 210000\n"
                          "Gid: 210000 210000 210000 210000\nGroups:\nNoNewPrivs: 1\n"
                          "Seccomp: 2\nSeccomp_filters: 1\nCapAmb: 0\nCapPrm: 0\nCapInh: 0\nCapEff: 0")
                (task / "status").write_text(status)
            self.plan._threads(root, root, 70)
            for before, after in (("CapPrm: 0", "CapPrm: 1"), ("CapInh: 0", "CapInh: 1"),
                                  ("CapAmb: 0", "CapAmb: 1"), ("Groups:", "Groups: 0"),
                                  ("NoNewPrivs: 1", "NoNewPrivs: 0"), ("Seccomp: 2", "Seccomp: 0"),
                                  ("Tgid: 70", "Tgid: 71"), ("NSpid: 71 2", "NSpid: 71")):
                (task / "status").write_text(status.replace(before, after))
                with self.assertRaises(PermissionError):
                    self.plan._threads(root, root, 70)

    def test_cleanup_observations(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "boot").write_text(self.key.boot)
            with patch.multiple(jailer, BOOT=root / "boot", CGROUP=root, JAILS=root), \
                    patch.object(jailer, "_hierarchy"), patch.object(jailer, "_trusted"):
                self.plan.verify_removed()
                for path in (self.plan.root.parent, root / self.plan.parent):
                    path.mkdir(parents=True)
                    with self.assertRaises(PermissionError):
                        self.plan.verify_removed()
                    path.rmdir()

    @unittest.skipUnless(sys.platform=="linux", "Linux credentials")
    def test_no_root(self):
        with patch.object(os, "getresuid", return_value=(1000,1000,0)), self.assertRaises(PermissionError):
            jailer.probe("/unused")

    @unittest.skipUnless(sys.platform=="linux" and os.getenv("VANDER_CELL_ASSETS"), "pinned jailer")
    def test_denied(self):
        report = jailer.probe(os.environ["VANDER_CELL_ASSETS"])
        self.assertTrue(report["clean"])
        self.assertEqual(report["refusal_state"], "QUARANTINE")
        self.assertEqual(report["launch"], "HOLD")
        self.assertEqual(report["unprivileged"], "ChangeFileOwner/EPERM")
        self.assertEqual(report["direct_io"], "CgroupFormat")
