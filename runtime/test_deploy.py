from dataclasses import replace
import hashlib
import multiprocessing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .deploy import Deployment, Operation
from .qualification import Profile
from .test_placement import IMAGE, message, report_for


def digest(data):
    return hashlib.sha256(data).hexdigest()


def interrupted_drain(path, op, sig, raw_key):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    owner = Ed25519PublicKey.from_public_bytes(raw_key)
    d = Deployment(path, None, lambda: 100, "test", {"admin": owner}, {})
    d.db.create_function("interrupt_worker", 0, lambda: os._exit(47))
    d.db.execute("""CREATE TEMP TRIGGER before_audit BEFORE INSERT ON fleet_events
                    BEGIN SELECT interrupt_worker(); END""")
    d.apply(op, sig)


class DeploymentTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "local"
        self.now = 100
        self.owners = {k: Ed25519PrivateKey.generate() for k in ("admin", "other")}
        self.keys = {(k, k): Ed25519PrivateKey.generate() for k in "abc"}
        self.restart()
        self.refresh()
        self.run_op("bootstrap", b"base")

    def restart(self):
        if hasattr(self, "d"):
            self.d.db.close()
        self.d = Deployment(self.path, lambda op, data, proof: proof == message(op, data),
                            lambda: self.now, "test", {k: v.public_key() for k,v in self.owners.items()},
                            {k: v.public_key() for k,v in self.keys.items()})
        self.addCleanup(self.d.db.close)

    def refresh(self):
        for name in "abc":
            data = report_for(name, self.now)
            _, report, profile, spare, now = data
            self.d.register(name, report, Profile(**profile), spare, now, message("register", data))

    def operation(self, action, package, name="", owner="admin"):
        revision, = self.d.db.execute("SELECT count(*)+1 FROM fleet_events").fetchone()
        return Operation("test", revision, owner, action, digest(package), name, name, self.now+100)

    def run_op(self, action, package, name="", owner="admin"):
        op = self.operation(action, package, name, owner)
        receipt = None
        if action == "confirm":
            receipt = self.keys[name, name].sign(b"installed-and-empty\n"+op.message())
        self.d.apply(op, self.owners[owner].sign(op.message()), package=package, receipt=receipt)

    def test_interrupted_rollback(self):
        self.run_op("upgrade", b"new")
        self.run_op("drain", b"new", "a")
        self.run_op("confirm", b"new", "a")
        self.run_op("drain", b"new", "b")
        self.restart()
        with self.assertRaises(PermissionError):
            self.run_op("finish", b"new")
        self.run_op("rollback", b"base")
        with self.assertRaises(PermissionError):
            self.run_op("confirm", b"new", "b")
        self.run_op("confirm", b"base", "b")
        with self.assertRaises(PermissionError):
            self.run_op("finish", b"base")
        self.run_op("drain", b"base", "a")
        self.run_op("confirm", b"base", "a")
        self.run_op("finish", b"base")
        self.assertEqual(self.d.db.execute("SELECT DISTINCT digest FROM versions").fetchall(),
                         [(digest(b"base"),)])
        self.assertEqual(self.d.db.execute("SELECT count(*) FROM fleet_events").fetchone(), (10,))

    def test_process_loss_before_audit(self):
        self.run_op("upgrade", b"new")
        op = self.operation("drain", b"new", "b")
        owner = self.owners["admin"]
        sig = owner.sign(op.message())
        self.d.db.close()
        child = multiprocessing.get_context("spawn").Process(
            target=interrupted_drain, args=(self.path, op, sig, owner.public_key().public_bytes_raw()))
        child.start()
        child.join(20)
        if child.is_alive():
            child.terminate()
            child.join()
        self.assertEqual(child.exitcode, 47)
        child.close()
        self.restart()
        self.assertEqual(self.d.db.execute("SELECT sum(draining) FROM workers").fetchone(), (0,))
        self.assertEqual(self.d.db.execute("SELECT draining FROM rollout").fetchone(), (None,))
        self.d.apply(op, sig)
        self.run_op("confirm", b"new", "b")

    def test_fencing(self):
        self.d.submit("j", "tenant", IMAGE)
        host, launch = self.d.reserve()
        op = self.operation("upgrade", b"new")
        sig = self.owners["admin"].sign(op.message())
        for altered in [replace(op, fleet="unknown"), replace(op, until_ns=0), replace(op, revision=3)]:
            with self.assertRaises(PermissionError):
                self.d.apply(altered, sig, package=b"new")
        with self.assertRaises(PermissionError):
            self.d.apply(op, sig, package=b"modified")
        self.d.apply(op, sig, package=b"new")
        with self.assertRaises(PermissionError):
            self.d.apply(op, sig, package=b"new")
        with self.assertRaises(PermissionError):
            self.run_op("drain", b"new", host, "other")
        self.run_op("drain", b"new", host)
        with self.assertRaises(PermissionError):
            self.run_op("confirm", b"new", host)
        with self.assertRaises(PermissionError):
            self.run_op("drain", b"new", "c")
        self.d.recover(host, launch, "replacement",
                       message("fenced-and-empty", [host, "j", host, 1]))
        self.assertNotEqual(self.d.reserve()[0], host)
        self.now += 10**10
        with self.assertRaises(PermissionError):
            self.run_op("confirm", b"new", host)
        self.refresh()
        confirm = self.operation("confirm", b"new", host)
        with self.assertRaises(PermissionError):
            self.d.apply(confirm, self.owners["admin"].sign(confirm.message()), receipt=b"bad")
        self.run_op("confirm", b"new", host)

    def test_complete_upgrade_and_revert(self):
        for action, package in [("upgrade", b"new"), ("rollback", b"base")]:
            self.run_op(action, package)
            for name in "abc":
                self.run_op("drain", package, name)
                self.restart()
                self.run_op("confirm", package, name)
            self.run_op("finish", package)
            self.assertEqual(self.d.db.execute("SELECT stable,target FROM rollout").fetchone(),
                             (digest(package), None))
