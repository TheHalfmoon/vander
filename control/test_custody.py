"""Private synthetic recovery tests for split custody. No KVM needed."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "linux", "Linux-only private custody")
class Custody(unittest.TestCase):
    def setUp(self):
        from .custody import Custodian, enroll
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store, self.keys, self.witness = (root / x for x in ("images", "keys", "witness"))
        for p in (self.store,self.keys,self.witness):
            p.mkdir(mode=0o700)
        self.identity = enroll(self.keys,self.witness)
        self.open = lambda: Custodian(self.store,self.keys,self.witness,self.identity)
        self.vault = self.open()
        self.vault.bind_cell()
        self.sid = "a"*32
        self.other = "b"*32
        self.binding = '["task","box",3,4,200]'
        self.file = self.store/(self.sid+".sleep")
        self.file.write_bytes(b"fixture")
        self.key, self.second = os.urandom(32), os.urandom(32)
        self.vault.register(self.sid,self.key,self.binding,200,7)
        self.vault.register(self.other,self.second,self.binding,200,7)

    def test_wrong_image_tree(self):
        from .custody import Custodian
        wrong = self.store.with_name("other")
        wrong.mkdir(mode=0o700)
        head = self.vault.checkpoint()
        with self.assertRaisesRegex(PermissionError, "wrong controller"):
            Custodian(wrong,self.keys,self.witness,self.identity).reconcile(set())
        self.assertEqual(self.vault.checkpoint(), head)
        self.assertEqual(self.file.read_bytes(), b"fixture")
        self.assertEqual(self.open().authorize(self.sid,self.binding,199), self.key)

    def test_restore_with_older_key_database(self):
        keys = self.vault.keys.read_bytes()
        self.assertNotIn(self.key,keys)
        self.assertNotIn(self.key,self.vault.path.read_bytes())
        self.assertEqual(self.vault.authorize(self.sid,self.binding,199),self.key)
        receipt = self.vault.destroy(self.sid,self.binding,"consumed")
        self.vault.keys.write_bytes(keys)
        self.file.write_bytes(b"fixture")
        restored = self.open()
        restored.reconcile({self.sid,self.other})
        self.assertTrue(restored.verify(receipt))
        self.assertEqual(restored.authorize(self.other,self.binding,199),self.second)
        with self.assertRaises(PermissionError):
            restored.authorize(self.sid,self.binding,199)
        with closing(sqlite3.connect(restored.keys)) as db:
            self.assertIsNone(db.execute("SELECT wrapped FROM envelopes WHERE sid=?", (self.sid,)).fetchone()[0])
        with self.assertRaises(sqlite3.IntegrityError):
            restored.register(self.sid,self.key,self.binding,200,7)

    def test_interrupted_disposal(self):
        # Process death after both erasures, before unlink and receipt.
        script = """
import sys,os
from control.custody import Custodian
from lab import portable
v=Custodian(*sys.argv[1:5])
portable.remove=lambda *args:os._exit(47)
v.destroy(*sys.argv[5:])
"""
        result = subprocess.run([sys.executable,"-B","-c",script,self.store,self.keys,self.witness,
            self.identity,self.sid,self.binding,"stopped"],timeout=12)
        self.assertEqual(result.returncode,47)
        self.assertTrue(self.file.exists())
        with self.assertRaises(PermissionError):
            self.open().authorize(self.sid,self.binding,199)
        receipt, = self.open().sweep(199)
        self.assertEqual(receipt["reason"],"stopped")
        self.assertTrue(self.open().verify(receipt))
        self.assertFalse(self.open().verify(dict(receipt,reason="expired")))

    def test_concurrent_replay(self):
        def dispose(reason):
            return self.open().destroy(self.sid,self.binding,reason)
        with ThreadPoolExecutor(4) as pool:
            receipts = list(pool.map(dispose,["stopped","consumed","expired","orphan"]*2))
        for receipt in receipts:
            self.assertEqual(receipt,receipts[0])
            self.assertTrue(self.open().verify(receipt))

    def test_expiry_rollback_and_failed_unlink(self):
        with self.assertRaises(PermissionError):
            self.vault.authorize(self.sid,self.binding,200)
        with self.assertRaises(PermissionError):
            self.open().authorize(self.sid,self.binding,100)
        with patch("lab.portable.remove",side_effect=OSError), self.assertRaises(OSError):
            self.vault.sweep(199)
        receipt, = self.open().sweep(199)
        self.assertEqual(receipt["reason"],"expired")
        self.assertTrue(self.open().verify(receipt))

    def test_deny_stale_witness(self):
        stale = self.vault.path.read_bytes()
        self.vault.destroy(self.sid,self.binding,"stopped")
        self.vault.path.write_bytes(stale)
        with self.assertRaisesRegex(PermissionError,"history mismatch"):
            self.open()

    def test_missing_or_replaced_domain(self):
        from .custody import enroll
        with self.assertRaises(FileExistsError):
            enroll(self.keys,self.witness)
        with self.assertRaises(PermissionError):
            enroll(self.keys,self.keys)
        self.identity = "0"*64
        with self.assertRaises(PermissionError):
            self.open()
        self.vault.path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.open()
        self.assertFalse(self.vault.path.exists())

    def test_rollback_of_both_stores(self):
        from .custody import Custodian
        def restore(head):
            return Custodian(self.store,self.keys,self.witness,self.identity,head)
        old = {p:p.read_bytes() for p in (self.vault.keys,self.vault.path)}
        self.vault.destroy(self.sid,self.binding,"stopped")
        retained = self.vault.checkpoint()
        self.vault.destroy(self.other,self.binding,"orphan")
        self.assertNotEqual(restore(retained).checkpoint(),retained)
        with self.assertRaises(PermissionError):
            restore("0"*64)
        for path, data in old.items():
            path.write_bytes(data)
        with self.assertRaisesRegex(PermissionError,"prefix"):
            restore(retained)

    def test_unauthenticated_wrap(self):
        from cryptography.exceptions import InvalidTag
        with closing(sqlite3.connect(self.vault.keys)) as db, db:
            db.execute("UPDATE envelopes SET wrapped=zeroblob(60) WHERE sid=?",(self.sid,))
        with self.assertRaises(InvalidTag):
            self.vault.authorize(self.sid,self.binding,1)
        with self.assertRaises(PermissionError):
            self.vault.authorize(self.other,self.binding.replace("task","another"),1)

    def test_no_partial_commit(self):
        with self.assertRaises(RuntimeError):
            with self.vault._tx() as db:
                db.execute("UPDATE sealed.envelopes SET wrapped=NULL")
                db.execute("UPDATE snapshots SET secret=NULL,reason='stopped',revoked_at=100")
                raise RuntimeError("abort both")
        self.assertEqual(self.open().authorize(self.sid,self.binding,199),self.key)
