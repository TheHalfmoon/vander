"""Fault injection only in the disposable PG18 fixture."""
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from control import jobs, test_pg_grants
from control.store import Problem, uid


class Boundary(test_pg_grants.Prepaid):
    def test_worker_lost_before_measurement(self):
        self.start()
        oid = self.submit()
        script = """
import json, os, sys
from control import jobs
from control.pg_grants import PgRenewableService
class Interrupted(PgRenewableService):
    def record_completion(self, oid, lease, stats, stored):
        if oid == expected and stats['exit_code'] == 0:
            os._exit(47)
dsn, owner, expected = json.load(sys.stdin)
jobs.execute(Interrupted(dsn, owner))
"""
        result = subprocess.run([sys.executable, "-B", "-c", script], text=True, timeout=20,
            cwd=Path(__file__).resolve().parents[2], input=json.dumps([self.dsn,self.owner,oid]))
        self.assertEqual(result.returncode,47)
        with self.peer.tx() as db:
            self.assertEqual(jobs.active(db,self.box)["state"],"launched")
        future = int(self.peer.clock())+50
        with patch.object(self.peer,"clock",lambda:future):
            self.peer.sweep()
            self.peer.sweep()
            with self.peer.tx() as db:
                job = jobs.active(db,self.box)
                self.assertEqual((job["state"],job["reason"]),("quarantine","STOP_UNCONFIRMED"))
                self.assertIsNone(db.execute("SELECT id FROM vander_prepaid.completions WHERE id=?",(oid,)).fetchone())
                self.assertIsNone(db.execute("SELECT id FROM journal WHERE id=?",(oid,)).fetchone())
                self.assertEqual(self.peer.budget(db,"wallet/"+self.org)["held"],140)
            with self.assertRaises(Problem):
                self.peer.post_completion(oid)
            self.assertIsNone(jobs.claim(self.peer))
            from control.recovery import Recovery, message
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            signer = Ed25519PrivateKey.generate()
            recovery = Recovery(self.peer, signer.public_key().public_bytes_raw())
            binding = recovery.binding(oid)
            proof = dict(observed_at=future,signature=signer.sign(message(binding,future)).hex())
            with self.assertRaisesRegex(Problem,"MEASUREMENT_REQUIRED"):
                recovery.accept(oid,proof)
            with self.peer.tx() as db:
                self.assertEqual(self.peer.budget(db,"wallet/"+self.org)["held"],140)
                self.assertEqual(jobs.active(db,self.box)["state"],"quarantine")

    def test_revoke_nonzero_before_measurement(self):
        self.start()
        oid = self.submit()
        record = self.service.record_completion
        def revoke(*args):
            self.peer.request("DELETE","/v1/keys/"+self.actor["id"],self.owner,key=uid())
            record(*args)
        with patch.object(self.service,"record_completion",side_effect=revoke):
            jobs.execute(self.service,runner=lambda *a,**kw:
                         dict(cpu_us=500000,wall_us=600000,peak_kib=1024,exit_code=0))
        self.assertFalse(self.peer.post_completion(oid))
        self.peer.sweep()
        self.check(2,0,1)
        with self.peer.tx() as db:
            self.assertGreater(self.peer.budget(db,"wallet/"+self.org)["spent"],0)


def load_tests(loader, tests, pattern):
    import unittest
    return unittest.TestSuite(Boundary(name) for name in Boundary.__dict__ if name.startswith("test_"))
