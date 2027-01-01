"""Plan invariants, cgroup readback and optional pinned Ubuntu refusal drill."""
from contextlib import ExitStack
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

    def pair(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = directory / "pair.db"
        other = replace(self.plan,uid=210001,gid=210001,launch=replace(self.key,identity="box-2"))
        ledger = jailer.Reservations(path)
        self.addCleanup(ledger.db.close)
        ledger.reserve(self.plan,other)
        return ledger,(self.plan,other),path

    def test_held_pair_never_calls_guardian(self):
        ledger,plans,_ = self.pair()
        with patch.object(jailer.guardian,"exchange") as exchange:
            for args in (plans, (self.plan,self.plan)):
                with self.assertRaises(PermissionError):
                    ledger.qualify_pair(*args,"lab","a"*64)
            exchange.assert_not_called()
        self.assertEqual([ledger.state(p) for p in plans],["RESERVED"]*2)

    def test_lost_guardian_fences_both_after_restart(self):
        ledger,plans,path = self.pair()
        with patch.object(jailer.Plan,"prepare"):
            for p in plans:
                ledger.prepare_once(p)
        ledger.db.close()
        ledger = jailer.Reservations(path)
        self.addCleanup(ledger.db.close)
        proof = dict(owners=[],fenced=True,clean=True)
        with patch.object(jailer.Plan,"verify_removed"), patch.object(
                jailer.guardian,"exchange",side_effect=[TimeoutError(),proof,dict(proof,owners=["old"]),proof]) as rpc:
            with self.assertRaises(ExceptionGroup):
                ledger.drain(*plans)
            self.assertEqual([ledger.state(p) for p in plans],["QUARANTINE","RETIRED"])
            with self.assertRaises(ExceptionGroup):
                ledger.drain(*plans)
            ledger.drain(*plans)
            ledger.drain(*plans)
            self.assertEqual([ledger.state(p) for p in plans],["RETIRED"]*2)
            self.assertEqual(rpc.call_count,4)
            self.assertTrue(all(call.args[0]=="fence-and-clean" for call in rpc.call_args_list))

    def test_pair_protocol(self):
        for fault in ("", "peer", "proof", "pidfd", "counter", "uid", "gid", "epoch", "bool"):
            with self.subTest(fault=fault), ExitStack() as stack:
                ledger,plans,_ = self.pair()
                def stub(obj,name,**kwargs):
                    return stack.enter_context(patch.object(obj,name,**kwargs))
                stack.enter_context(patch.dict(jailer.LOCK,launch="QUALIFIED"))
                stub(jailer.Plan,"prepare")
                stub(jailer.Plan,"verify_removed")
                stub(jailer.Plan,"verify_scope")
                baseline = dict(cpu_us=10,rbytes=20,wbytes=0,rios=2,wios=0)
                post = dict(baseline,cpu_us=15,rbytes=30,rios=3)
                stub(jailer.Plan,"observe",side_effect=[baseline,baseline,post,
                    baseline if fault=="counter" else post])
                stub(os,"pidfd_open",side_effect=[500,501],create=True)
                stub(os,"close")
                stack.enter_context(patch("select.select",return_value=([500] if fault=="pidfd" else [],[],[])))
                stub(jailer,"Machine")
                peers = [dict(uid=p.uid,gid=p.gid,pid=70+i,root=str(p.root)) for i,p in enumerate(plans)]
                if fault=="peer":
                    peers[1]["pid"] = peers[0]["pid"]
                if fault in ("uid","gid"):
                    peers[1][fault] = float(peers[1][fault])
                stub(jailer.guardian,"provision",side_effect=peers)
                def exchange(operation,key,**params):
                    if operation=="bind-isolation":
                        return dict(bound=True)
                    if operation=="fence-and-clean":
                        return dict(owners=[],fenced=True,clean=True)
                    self.assertEqual(operation,"isolation-canary")
                    self.assertEqual([o["identity"] for o in params["owners"]],["box-1","box-2"])
                    if fault in ("epoch","bool"):
                        owner = params["owners"][0]
                        owner["epoch"] = (float if fault=="epoch" else bool)(owner["epoch"])
                    return dict(owners=params["owners"],identity_denied=True,network_denied=True,
                                cpu_limited=True,memory_limited=True,pids_limited=True,
                                io_limited=fault!="proof",watchdog=True)
                stub(jailer.guardian,"exchange",side_effect=exchange)
                if fault:
                    with self.assertRaises(PermissionError):
                        ledger.qualify_pair(*plans,"lab","a"*64)
                else:
                    result = ledger.qualify_pair(*plans,"lab","a"*64)
                    self.assertEqual(result,dict(launch="HOLD",samples=[post,post]))
                self.assertEqual([ledger.state(p) for p in plans],["RETIRED"]*2)

    @unittest.skipUnless(sys.platform=="linux", "Linux backing device")
    def test_device_and_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with patch.multiple(jailer,JAILS=root,CGROUP=root), patch.object(
                    jailer.Plan,"verify_scope",return_value=1), patch.object(jailer,"_trusted"):
                self.plan.root.mkdir(parents=True)
                disk = self.plan.root / "rootfs"
                disk.write_bytes(b"image")
                leaf = root/self.plan.parent
                leaf.mkdir(parents=True)
                fields = {"memory.current":"128","pids.current":"3","memory.events":"oom_kill 0",
                          "pids.events":"max 0","io.stat":"8:0 rbytes=16 wbytes=0 rios=2 wios=0"}
                for name,value in fields.items():
                    (leaf/name).write_text(value)
                with patch.object(os,"major",return_value=8),patch.object(os,"minor",return_value=0):
                    self.assertEqual(self.plan.observe(70)["rbytes"],16)
                    for seen, expected in ((1,0),(0,1),(2,1)):
                        (leaf/"pids.events").write_text(f"max {seen}")
                        with self.assertRaises(PermissionError):
                            self.plan.observe(70,expected)
                    (leaf/"pids.events").write_text("max 1")
                    self.plan.observe(70,1)
                    (leaf/"pids.events").write_text("max 0")
                    for name,value in (("io.stat","9:0 rbytes=1"),("io.stat",fields["io.stat"]+"\\n8:1 rbytes=1"),
                                       ("io.stat",fields["io.stat"]+" rios=2"),("pids.current","257"),
                                       ("memory.current",str(4352*2**20+1)),("memory.events","oom_kill 1")):
                        (leaf/name).write_text(value)
                        with self.assertRaises(PermissionError):
                            self.plan.observe(70)
                        (leaf/name).write_text(fields[name])
                    with self.assertRaises(PermissionError):
                        replace(self.plan,minor=1).observe(70)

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
