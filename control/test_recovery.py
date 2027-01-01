"""Disposable SQLite or isolated PG18 via VANDER_RECOVERY_PG=18 inside pg_virtualenv."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import jobs
from .recovery import Recovery, message
from .service import Service
from .store import Problem, uid


class Witness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "recovery.db"
        if os.environ.get("VANDER_RECOVERY_PG") == "18":
            import psycopg
            schema = "recovery_" + uid()
            with psycopg.connect("postgresql:///postgres") as conn:
                self.assertEqual(conn.info.server_version // 10000, 18)
                conn.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(schema)))
            self.path = "postgresql:///postgres?options=-csearch_path%3D" + schema
        self.now = 1800000000
        self.signer = Ed25519PrivateKey.generate()
        self.public = self.signer.public_key().public_bytes_raw()
        self.owner = uid()
        self.open(True)
        self.token = self.service.request("POST", "/v1/keys", self.owner, dict(
            task="demo-task", project="demo", ttl_s=600, scopes=["run","read","stop","files"]), uid())[1]["token"]
        self.box = self.service.request("POST", "/v1/sandboxes", self.token, dict(
            task="demo-task", ttl_s=600, budget_u=500, template="python-v1"), uid())[1]["resource"]
        self.url = "/v1/sandboxes/" + self.box
        self.op = self.service.request("POST", self.url + "/commands", self.token,
                                       dict(argv=["pwd"], timeout_s=2), uid(), '"1"')[1]["id"]

    def open(self, bootstrap=False):
        self.service = Service(self.path, self.owner, mode="linux-dev", bootstrap=bootstrap,
                               clock=lambda: self.now)
        self.recovery = Recovery(self.service, self.public)

    def expire(self, stop=True):
        if stop:
            self.service.request("DELETE", self.url, self.token, key=uid())
        self.now += 10
        self.service.sweep()
        self.binding = self.recovery.binding(self.op)

    def lost(self, stop=True):
        self.assertEqual(jobs.claim(self.service)[0], self.op)
        with self.service.job_tx(self.op) as db:
            db.execute("UPDATE jobs SET state='launched' WHERE id=?", (self.op,))
        with self.assertRaisesRegex(Problem, "NOT_QUARANTINED"):
            self.recovery.binding(self.op)
        self.expire(stop)

    def proof(self, observed=None, signer=None, **changes):
        when = self.now if observed is None else observed
        signature = (signer or self.signer).sign(message({**self.binding, **changes}, when))
        return dict(observed_at=when, signature=signature.hex())

    def check_state(self, state, held, receipts):
        self.assertEqual(self.service.request("GET", self.url, self.token)[1]["state"], state)
        with self.service.tx() as db:
            b = self.service.budget(db, "task/demo-task")
            self.assertEqual((b["spent"], b["held"]), (0, held))
            self.assertFalse(db.execute("SELECT 1 FROM samples").fetchone())
            self.assertEqual(db.execute("SELECT count(*) n FROM audit WHERE action='witness-stop'").fetchone()["n"],
                             receipts)

    def test_wrong_evidence(self):
        self.lost()
        for proof in (self.proof(lease=uid()), self.proof(operation=uid()), self.proof(box=uid()),
                      self.proof(signer=Ed25519PrivateKey.generate()), self.proof(self.now+1),
                      self.proof(self.now-30), {}, {"observed_at": True, "signature": "0"*128}):
            with self.assertRaises(Problem):
                self.recovery.accept(self.op, proof)
        self.check_state("STOPPING", self.service.hold, 0)

    def test_reopen_concurrent_replay(self):
        self.lost()
        proof = self.proof()
        self.open()
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda _: self.recovery.accept(self.op, proof), range(12)))
        self.assertTrue(all(r == results[0] for r in results))
        self.now += 60
        self.open()
        self.assertEqual(self.recovery.accept(self.op, proof), results[0])
        with self.assertRaisesRegex(Problem, "NOT_QUARANTINED"):
            self.recovery.accept(self.op, self.proof())
        self.check_state("TERMINATED", 0, 1)

    def test_rollback(self):
        self.lost(False)
        proof = self.proof()
        with patch.object(self.service, "stop", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                self.recovery.accept(self.op, proof)
        self.open()
        self.check_state("READY", self.service.hold, 0)
        self.recovery.accept(self.op, proof)
        self.check_state("PAUSED", 0, 1)

    def test_late_worker(self):
        def delayed(*args, **kwargs):
            self.expire()
            return dict(cpu_us=500, peak_kib=32, wall_us=1000, exit_code=0)
        with patch("runner.worker.run", side_effect=delayed):
            self.assertTrue(jobs.execute(self.service))
        self.check_state("STOPPING", self.service.hold, 0)
        self.recovery.accept(self.op, self.proof())
        self.check_state("TERMINATED", 0, 1)

    @unittest.skipUnless(os.environ.get("VANDER_RECOVERY_LINUX") == "1", "requires Linux worker")
    def test_real_worker_delayed_completion(self):
        from runner.worker import run
        completed = []
        def late(*args, **kwargs):
            stats = run(*args, **kwargs)
            completed.append(stats)
            self.expire()
            return stats
        with patch("runner.worker.run", side_effect=late):
            self.assertTrue(jobs.execute(self.service))
        self.assertEqual(completed[0]["exit_code"], 0)
        self.check_state("STOPPING", self.service.hold, 0)
        self.recovery.accept(self.op, self.proof())
        self.check_state("TERMINATED", 0, 1)
