"""Faults against per-epoch shadow metering. No external accounts."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import resource_intervals as m
from .store import Problem


def sample(n, **extra):
    return dict(cpu_us=n*300000, mono_ns=n*m.SECOND, ram=2**29, retained=10, stored=4) | extra


class Resources(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a = Path(tmp.name)/"meter"
        self.b = Path(tmp.name)/"witness"
        m.provision(self.a)
        m.provision(self.b)
        self.binding = dict(task="test", box="vm", epoch="nonce", boot="boot", grant_u=600)
        self.key = Ed25519PrivateKey.generate()
        self.account = Ed25519PrivateKey.generate()
        self.writer = self.open()
        self.args = self.a, self.b, self.binding, self.writer.public
        self.writer.append(sample(0))

    def open(self):
        return m.Meter(self.a, self.b, self.binding, self.key)

    def post(self):
        return m.settle(*self.args, self.account)

    def test_integral_and_retry(self):
        self.writer.append(sample(1, stored=8, retained=0))
        self.writer.append(sample(2), closed=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            receipts = list(pool.map(lambda _: self.post(), range(4)))
        self.assertEqual([receipts[0]]*4, receipts)
        receipt = receipts[0]
        data = m.verify(*self.args, m._public(self.account), receipt)
        self.assertEqual(data["usage"], dict(cpu_us=600000, elapsed_ns=2*m.SECOND,
                         ram_byte_ns=(2**30)*m.SECOND, stored_byte_ns=12*m.SECOND,
                         snapshot_byte_ns=10*m.SECOND))
        self.assertEqual(data["shadow_u"], 6)
        with self.assertRaisesRegex(Problem,"POST_ROLLBACK"):
            m.verify(*self.args, m._public(self.account), dict(receipt,signature=""))
        with self.assertRaisesRegex(Problem,"CLOSED"):
            self.open().append(sample(3))

    def test_conflicting_binding_and_identity(self):
        with self.assertRaises(Problem):
            m.Meter(self.a, self.a, self.binding, self.key)
        with self.assertRaises(Problem):
            m.Meter(self.a, self.b, dict(self.binding,box="moved"), self.key)
        with self.assertRaises(Problem):
            m.settle(*self.args, self.key)

    def test_racing_writers(self):
        other = self.open()
        self.writer.append(sample(1))
        with self.assertRaisesRegex(Problem,"STALE"):
            other.append(sample(1))

    def test_lost_ack_and_missing_tail(self):
        old = self.b.read_bytes()
        self.writer.append(sample(1))
        self.b.write_bytes(old)
        with self.assertRaises(Problem):
            self.post()
        restarted = self.open()
        restarted.append(sample(2),closed=True)
        self.b.write_bytes(old)
        with self.assertRaisesRegex(Problem,"ANCHOR_GAP"):
            self.open()

    def test_interruption_between_commits(self):
        # Exit after meter commit but before delivery to the accounting witness.
        code = """
import os, sys
from pathlib import Path
from control.test_resource_intervals import sample, m, Ed25519PrivateKey
import json
a, b = map(Path,sys.argv[1:3])
key = Ed25519PrivateKey.from_private_bytes(sys.stdin.buffer.read())
writer = m.Meter(a,b,json.loads(sys.argv[3]),key)
extend = writer._extend
def crash(db,row):
    if Path(db.execute('PRAGMA database_list').fetchone()[2]) == b:
        os._exit(47)
    extend(db,row)
writer._extend=crash
writer.append(sample(1),closed=True)
"""
        import json
        raw = self.key.private_bytes_raw()
        proc = subprocess.run([sys.executable,"-B","-c",code,str(self.a),str(self.b),
                               json.dumps(self.binding)], input=raw,timeout=10)
        self.assertEqual(proc.returncode,47)
        with self.assertRaisesRegex(Problem,"INCOMPLETE"):
            self.post()
        self.assertTrue(self.open().closed)
        self.assertEqual(self.post(), self.post())

    def test_tampering_or_middle_gap(self):
        self.writer.append(sample(1))
        self.writer.append(sample(2),closed=True)
        for change in ("UPDATE log SET raw=x'00' WHERE n=2","DELETE FROM log WHERE n=2"):
            prior = self.a.read_bytes()
            with m.transaction(self.a) as db:
                db.execute(change)
            with self.assertRaises(Problem):
                self.post()
            self.a.write_bytes(prior)

    def test_delayed_and_negative(self):
        for p in (sample(1,cpu_us=-1),sample(1,ram=True),sample(0),sample(2)):
            with self.assertRaises(Problem):
                self.writer.append(p)
        with self.assertRaises(Problem):
            self.post()

    def test_no_post_over_cap(self):
        self.writer.append(sample(1,cpu_us=100_000_000),closed=True)
        with self.assertRaisesRegex(Problem,"GRANT_EXCEEDED"):
            self.post()
        with m.transaction(self.b) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM posted").fetchone(),(0,))

    def test_file_inventory(self):
        path = self.a.parent/"payload"
        self.assertEqual(m.logical([path]),0)
        path.write_bytes(b"12345")
        self.assertEqual(m.logical([path]),5)
        with self.assertRaises(Problem):
            m.logical([path,path])
        with self.assertRaises(Problem):
            m.logical([path.parent])

    def test_read_only_comparison(self):
        self.writer.append(sample(1),closed=True)
        receipt = self.post()
        with m.transaction(self.a) as db:
            db.row_factory = sqlite3.Row
            db.execute("CREATE TABLE vm_sessions(box,epoch,boot)")
            db.execute("INSERT INTO vm_sessions VALUES('vm','nonce','boot')")
            class Service:
                hold = 600
                @contextmanager
                def tx(self):
                    yield db
            data = dict(backend="firecracker-dev",meter=[],entries=[
                dict(id="vm/vm",box="vm",reason="firecracker-dev",debit=2,cpu=300000)])
            # Release the write transaction before the verifier acquires its own pair.
            db.commit()
            with patch("control.evidence.history",return_value=dict(data=data)):
                def compare():
                    return m.reconcile(Service(),1,b"synthetic",*self.args,m._public(self.account),receipt)
                self.assertEqual(compare()["cpu_delta_us"],0)
                data["meter"].append(dict(action="restart",box="vm"))
                with self.assertRaisesRegex(Problem,"SINGLE_EPOCH"):
                    compare()
