"""Synthetic reports only. The opt-in tests run the actual private guardian and VMM."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import incidents as ops
from .store import Problem, Store, uid


class Scope(unittest.TestCase):
    def test_dynamic_membership(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder)/"db", uid())
            with store.tx() as db:
                for sql in ops.SCHEMA.split(";"):
                    if sql.strip():
                        db.execute(sql)
                db.execute("INSERT INTO incidents VALUES('a','org','demo-org','spam','confirmed')")
                store.seed(db, "later", "demo", "agent", "demo-org", 1000)
                store.seed(db, "other", "other", "other", "other", 1000)
                self.assertTrue(ops.blocked(db, "later"))
                self.assertFalse(ops.blocked(db, "other"))
                db.execute("UPDATE incidents SET state='reinstated'")
                self.assertFalse(ops.blocked(db, "later"))


@unittest.skipUnless(sys.platform == "linux", "Linux controller imports")
class Appeal(unittest.TestCase):
    def setUp(self):
        from .microvm import MicroVM, SCHEMA
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now, self.owner = 1000, uid()
        self.signer = Ed25519PrivateKey.generate()
        self.public = self.signer.public_key().public_bytes_raw()
        # Exercise the serial SQLite transaction path without starting a VMM.
        vm = self.vm = MicroVM.__new__(MicroVM)
        vm.shutdown, vm.guard = threading.Event(), threading.Lock()
        Store.__init__(vm, Path(tmp.name)/"cell", self.owner, clock=lambda: self.now)
        with vm.tx() as db:
            for sql in SCHEMA.split(";"):
                if sql.strip():
                    db.execute(sql)
        self.case = self.suspended()

    def suspended(self):
        case = ops.report(self.vm, self.owner, "task", "demo-task", "spam")
        ops.suspend(self.vm, self.owner, case)
        return case

    def test_review_authority_and_scope(self):
        vm, owner, case = self.vm, self.owner, self.case
        other = self.suspended()
        for item in (case, other):
            ops.confirm(vm, owner, item)
        with self.assertRaisesRegex(Problem, "REVIEW_DISABLED"):
            ops.appeal_request(vm, owner, case)
        ops.configure_reviewer(vm, self.public)
        with self.assertRaisesRegex(Problem, "REVIEW_PINNED"):
            ops.configure_reviewer(vm, self.public)
        data = ops.appeal_request(vm, owner, case)
        self.assertEqual(json.loads(data)["case"]["id"], case)
        sig = self.signer.sign(data)
        ops.appeal_request(vm, owner, other)
        for token, item, proof in (
                (owner, case, None), (uid(), case, sig), (owner, other, sig),
                (owner, case, Ed25519PrivateKey.generate().sign(data)),
                (owner, case, self.signer.sign(data.replace(b"spam", b"fraud")))):
            with self.assertRaises(Problem):
                ops.reinstate(vm, token, item, proof)
        self.now -= 1
        with self.assertRaisesRegex(Problem, "APPEAL_EXPIRED"):
            ops.reinstate(vm, owner, case, sig)
        self.now += 1+ops.APPEAL_SECONDS
        with self.assertRaisesRegex(Problem, "APPEAL_EXPIRED"):
            ops.reinstate(vm, owner, case, sig)
        self.assertEqual(len(ops.inspect(vm, owner, case)["history"]), 3)
        sig = self.signer.sign(ops.appeal_request(vm, owner, case))
        current = self.signer.sign(ops.appeal_request(vm, owner, case))
        with self.assertRaisesRegex(Problem, "APPEAL_INVALID"):
            ops.reinstate(vm, owner, case, sig)
        with ThreadPoolExecutor(4) as pool:
            attempts = [pool.submit(ops.reinstate, vm, owner, case, current) for _ in range(12)]
            errors = [str(f.exception()) for f in attempts]
        self.assertEqual(errors.count("None"), 1)
        self.assertEqual(errors.count("INCIDENT_STATE"), 11)
        history = ops.inspect(vm, owner, case)["history"]
        self.assertEqual([r["actor"] for r in history],
                         ["owner"]*3+["reviewer/"+hashlib.sha256(self.public).hexdigest(), "owner"])
        with vm.tx() as db:
            self.assertTrue(ops.blocked(db, "demo-task"))
            self.assertEqual(db.execute("SELECT signature FROM incident_appeals WHERE incident=?",
                                        (case,)).fetchone()[0], current)

    def test_reconciliation_limits(self):
        vm, owner, case = self.vm, self.owner, self.case
        with vm.tx() as db:
            db.execute("INSERT INTO boxes VALUES('a','demo-task','TERMINATED',1,1,1,NULL,NULL)")
            db.executemany("INSERT INTO movements VALUES('a',?,'2026-01-01',0,0)",
                           ((i,) for i in range(ops.MAX_LEDGER_ROWS)))
            db.executemany("INSERT INTO budgets(id,cap) VALUES(?,1)",
                           ((k,) for k in ("box/a","period/demo-org/2026-01-01","period/demo-org/2026-01")))
            db.executemany("INSERT INTO budgets(id,cap) VALUES(?,1)",
                           ((str(i),) for i in range(ops.MAX_LEDGER_ROWS-7)))
        with self.assertRaisesRegex(Problem, "RECONCILIATION_LIMIT"):
            ops.confirm(vm, owner, case)
        with vm.tx() as db:
            db.execute("DELETE FROM budgets WHERE id='0'")
            db.execute("UPDATE budgets SET spent=1 WHERE id='wallet/demo-org'")
        with self.assertRaisesRegex(Problem, "ACCOUNTING_MISMATCH"):
            ops.confirm(vm, owner, case)
        self.assertEqual(ops.inspect(vm, owner, case)["state"], "suspended")
        with vm.tx() as db:
            db.execute("UPDATE budgets SET spent=0 WHERE id='wallet/demo-org'")
        ops.confirm(vm, owner, case)
        ops.configure_reviewer(vm, self.public)
        signature = self.signer.sign(ops.appeal_request(vm, owner, case))
        with vm.tx() as db:
            db.execute("INSERT INTO movements VALUES('a',?,'2026-01-01',0,0)", (ops.MAX_LEDGER_ROWS,))
        with self.assertRaisesRegex(Problem, "RECONCILIATION_LIMIT"):
            ops.confirm(vm, owner, case)
        with self.assertRaisesRegex(Problem, "RECONCILIATION_LIMIT"):
            ops.reinstate(vm, owner, case, signature)
        self.assertEqual(ops.inspect(vm, owner, case)["state"], "confirmed")


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_CELL_ASSETS"), "requires KVM assets")
class Incidents(unittest.TestCase):
    def setUp(self):
        from .microvm import MicroVM
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.owner = uid()
        self.start = lambda: MicroVM(Path(tmp.name)/"cell", self.owner, mode="firecracker-dev",
                                     assets=os.environ["VANDER_CELL_ASSETS"])
        self.vm = self.start()
        self.addCleanup(lambda: self.vm.close())
        self.token = self.issue()
        self.spec = dict(task="demo-task", template="summary-v1", budget_u=1000, ttl_s=45)
        self.key = uid()

    def issue(self):
        return self.vm.request("POST", "/v1/keys", self.owner, dict(task="demo-task", project="demo",
                               scopes=["read", "run", "files", "stop"], ttl_s=600), uid())[1]["token"]

    def launch(self):
        ticket = self.vm.request("POST", "/v1/sandboxes", self.token, self.spec, self.key)[1]
        bid = ticket["resource"]
        self.wait_for(bid, "READY")
        return bid

    def wait_for(self, bid, state):
        until = time.monotonic()+20
        while time.monotonic() < until:
            with self.vm.tx() as db:
                actual = db.execute("SELECT state FROM boxes WHERE id=?", (bid,)).fetchone()[0]
                if actual == state:
                    return
            time.sleep(.05)
        self.fail((state, actual))

    def test_suspend_and_appeal(self):
        from .microvm import gone
        vm, owner = self.vm, self.owner
        bid = self.launch()
        vm.request("PUT", "/v1/sandboxes/"+bid+"/files", self.token,
                   dict(path="data.json", text="[1]"), uid(), '"1"')
        case = ops.report(vm, owner, "task", "demo-task", "mining")
        for fn in (ops.suspend, ops.confirm, ops.reinstate, ops.inspect):
            with self.assertRaisesRegex(Problem, "OPERATOR"):
                fn(vm, self.token, case)
        with vm.tx() as db:
            v = db.execute("SELECT * FROM vm_sessions WHERE box=?", (bid,)).fetchone()
            self.assertFalse(gone(v["boot"], v["scope"]))
        ops.suspend(vm, owner, case)
        ops.suspend(vm, owner, case)
        with self.assertRaisesRegex(Problem, "INCIDENT_STATE"):
            ops.reinstate(vm, owner, case)
        with self.assertRaisesRegex(Problem, "SUSPENDED"):
            vm.request("POST", "/v1/sandboxes", self.token, self.spec, self.key)
        with self.assertRaisesRegex(Problem, "SUSPENDED"):
            vm.request("POST", "/v1/sandboxes", self.issue(), self.spec, uid())
        self.wait_for(bid, "TERMINATED")
        self.assertTrue(gone(v["boot"], v["scope"]))
        receipt = vm.receipts/(v["epoch"]+".fenced")
        saved = receipt.read_bytes()
        receipt.write_bytes(b"invalid")
        with self.assertRaisesRegex(Problem, "STOP_UNVERIFIED"):
            ops.confirm(vm, owner, case)
        receipt.write_bytes(saved)
        with vm.tx() as db:
            db.execute("UPDATE budgets SET held=1 WHERE id=?", ("box/"+bid,))
        with self.assertRaisesRegex(Problem, "ACCOUNTING_MISMATCH"):
            ops.confirm(vm, owner, case)
        with vm.tx() as db:
            db.execute("UPDATE budgets SET held=0 WHERE id=?", ("box/"+bid,))
        for key in ("wallet/demo-org", "task/demo-task", "org/demo-org"):
            with vm.tx() as db:
                db.execute("UPDATE budgets SET held=held+1 WHERE id=?", (key,))
            with self.assertRaisesRegex(Problem, "ACCOUNTING_MISMATCH"):
                ops.confirm(vm, owner, case)
            with vm.tx() as db:
                db.execute("UPDATE budgets SET held=held-1 WHERE id=?", (key,))
        ops.confirm(vm, owner, case)
        ops.confirm(vm, owner, case)
        proof, = ops.inspect(vm, owner, case)["sessions"]
        self.assertEqual(proof["proof"], "guardian")
        with vm.tx() as db:
            self.assertEqual(db.execute("SELECT debit FROM journal WHERE id=?", ("vm/"+bid,)).fetchone()[0],
                             proof["gross_u"])
            for key in ("task/demo-task", "wallet/demo-org", "org/demo-org"):
                budget = vm.budget(db, key)
                self.assertEqual((budget["held"], budget["spent"]), (0, proof["gross_u"]))
        org_case = ops.report(vm, owner, "org", "demo-org", "fraud")
        ops.suspend(vm, owner, org_case)
        ops.confirm(vm, owner, org_case)
        signer = Ed25519PrivateKey.generate()
        ops.configure_reviewer(vm, signer.public_key().public_bytes_raw())
        old = signer.sign(ops.appeal_request(vm, owner, case))
        vm.close()
        self.vm = vm = self.start()
        with self.assertRaisesRegex(Problem, "REVIEW_DISABLED"):
            ops.reinstate(vm, owner, case, old)
        ops.configure_reviewer(vm, signer.public_key().public_bytes_raw())
        with self.assertRaisesRegex(Problem, "APPEAL_CHANGED"):
            ops.reinstate(vm, owner, case, old)
        ops.reinstate(vm, owner, case, signer.sign(ops.appeal_request(vm, owner, case)))
        with self.assertRaisesRegex(Problem, "SUSPENDED"):
            vm.request("GET", "/v1/balance", self.token)
        ops.reinstate(vm, owner, org_case, signer.sign(ops.appeal_request(vm, owner, org_case)))
        self.assertEqual(vm.request("GET", "/v1/sandboxes/"+bid, self.token)[1]["state"], "TERMINATED")
        history = ops.inspect(vm, owner, case)["history"]
        self.assertEqual([r["action"] for r in history],
                         ["incident-"+s for s in ("reported", "suspended", "confirmed", "approved", "reinstated")])
        self.key = uid()
        self.assertNotEqual(self.launch(), bid)

    def test_missing_proof_quarantines(self):
        vm, owner = self.vm, self.owner
        bid = self.launch()
        case = ops.report(vm, owner, "org", "demo-org", "emergency")
        with patch("lab.guardian.verify", return_value=False):
            ops.suspend(vm, owner, case)
            self.wait_for(bid, "QUARANTINE")
            with self.assertRaisesRegex(Problem, "STOP_PENDING"):
                ops.confirm(vm, owner, case)
            with vm.tx() as db:
                self.assertEqual(vm.budget(db, "box/"+bid)["held"], vm.hold)
        vm.close()
        self.vm = vm = self.start()
        ops.confirm(vm, owner, case)
        session, = ops.inspect(vm, owner, case)["sessions"]
        self.assertEqual((session["proof"], session["gross_u"]), ("guardian", 0))
        with vm.tx() as db:
            self.assertEqual(vm.budget(db, "box/"+bid)["held"], 0)
