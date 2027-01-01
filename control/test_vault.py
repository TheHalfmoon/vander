"""Linux-only local custody tests. No guest, controller server or KVM required."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "linux", "Linux checkpoint storage")
class VaultTest(unittest.TestCase):
    def setUp(self):
        from .vault import Vault
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(
            dir="/tmp", prefix="vander-cell-")))
        self.store = self.root / "snapshots"
        self.store.mkdir(mode=0o700)
        self.vault = Vault(self.store)
        self.open = lambda: Vault(self.store)
        self.sid = "a" * 32
        self.file = self.store / (self.sid + ".sleep")
        self.key = os.urandom(32)
        self.binding = '["task","box",3,4,200]'
        self.args = (self.sid, self.key, self.binding, 200, 7)
        self.identity = (self.sid, self.binding)

    def test_registration(self):
        for args in (("../", *self.args[1:]), (self.sid, b"x", *self.args[2:]),
                     (self.sid, self.key, self.binding, 201, 7),
                     (self.sid, self.key, self.binding + " ", 200, 7),
                     (self.sid, self.key, '["task","box",true,4,200]', 200, 7),
                     (*self.args[:-1], 0)):
            with self.assertRaises(ValueError):
                self.vault.register(*args)
        self.vault.register(*self.args)
        for field in ("task", "box", "3", "4", "200"):
            wrong = self.binding.replace(field, field + "1")
            with self.assertRaises(PermissionError):
                self.vault.authorize(self.sid, wrong, 199)
            with self.assertRaises(PermissionError):
                self.vault.destroy(self.sid, wrong, "stopped")
        self.assertEqual(self.open().authorize(*self.identity, 199), self.key)
        with self.assertRaises(PermissionError):
            self.vault.authorize(*self.identity, 200)
        with self.assertRaises(PermissionError):
            self.open().authorize(*self.identity, 199)
        self.assertEqual(self.vault.sweep(199)[0]["reason"], "expired")

    def test_restore_old_controller(self):
        from lab import portable
        self.enterContext(patch.object(portable.smoke, "RAM", 1))
        paths = [self.root / name for name in ("state", "memory")]
        for path, size in zip(paths, (128, portable.CHUNK)):
            path.write_bytes(os.urandom(size))
            path.chmod(0o600)
        ref = dict(version=1, root=str(self.root), nonce="f"*32, tick=9,
                   hashes=[portable.smoke.digest(p) for p in paths])
        image = "c"*64
        size = portable.save(self.store, self.sid, self.key, ref, image, binding=self.binding)
        self.vault.register(*self.args[:-1], size)
        backup = self.root / "controller.db"
        with closing(sqlite3.connect(backup)) as db, db:
            db.execute("CREATE TABLE checkpoints(sid TEXT, binding TEXT)")
            db.execute("INSERT INTO checkpoints VALUES (?,?)", self.identity)
        snapshot = self.file.read_bytes()
        old = backup.read_bytes()
        self.assertNotIn(self.key, old)
        with portable.restore(self.store, self.sid, self.open().authorize(*self.identity, 199),
                              image, binding=self.binding) as restored:
            self.assertEqual(restored["nonce"], ref["nonce"])
        receipt = self.vault.destroy(*self.identity, "consumed")
        self.assertTrue(self.open().verify(json.loads(json.dumps(receipt))))
        self.assertEqual(receipt["size"], size)
        self.assertFalse(self.vault.verify(dict(receipt, reason="stopped")))
        self.assertFalse(self.vault.verify(dict(receipt, size=float(size))))
        self.assertEqual(self.open().destroy(*self.identity, "stopped"), receipt)
        self.assertNotIn(self.key, self.vault.path.read_bytes())
        backup.unlink()
        backup.write_bytes(old)
        self.file.write_bytes(snapshot)
        self.file.chmod(0o600)
        self.assertFalse(self.open().verify(receipt))
        with closing(sqlite3.connect(backup)) as db:
            identity = db.execute("SELECT * FROM checkpoints").fetchone()
        with self.assertRaises(PermissionError):
            self.open().authorize(*identity, 199)
        self.assertEqual(self.open().destroy(*identity, "stopped"), receipt)
        self.assertTrue(self.open().verify(receipt))
        for sid, key in ((self.sid, os.urandom(32)), ("b"*32, self.key)):
            with self.assertRaises(sqlite3.IntegrityError):
                self.open().register(sid, key, *self.args[2:])

    def test_retry_failed_removal(self):
        self.file.write_bytes(b"content")
        self.vault.register(*self.args)
        with patch("lab.portable.remove", side_effect=OSError), self.assertRaises(OSError):
            self.vault.destroy(*self.identity, "orphan")
        self.assertTrue(self.file.exists())
        with self.assertRaises(PermissionError):
            self.open().authorize(*self.identity, 100)
        # Unlink succeeded but its directory fsync failed.
        with patch("lab.portable._sync", side_effect=OSError), self.assertRaises(OSError):
            self.vault.sweep(100)
        self.assertFalse(self.file.exists())
        receipt, = self.open().sweep(100)
        self.assertTrue(self.open().verify(receipt))
        self.assertEqual(receipt["reason"], "orphan")
        self.assertEqual(self.vault.sweep(200), [])

    def test_sweep_continues_after_error(self):
        self.vault.register(*self.args)
        self.file.mkdir()
        other = "b"*32
        self.vault.register(other, os.urandom(32), *self.args[2:])
        self.assertEqual(self.vault.sweep(199), [])
        with self.assertRaises(IsADirectoryError):
            self.vault.sweep(200)
        for sid in (other, self.sid):
            with self.assertRaises(PermissionError):
                self.open().authorize(sid, self.binding, 199)
        self.file.rmdir()
        receipt, = self.open().sweep(201)
        self.assertEqual(receipt["sid"], self.sid)
        self.assertEqual(receipt["reason"], "expired")

    def test_private_storage(self):
        self.assertFalse(self.vault.path.stat().st_mode & 0o077)
        self.store.chmod(0o755)
        with self.assertRaises(PermissionError):
            self.vault.register(*self.args)
        self.store.chmod(0o700)
        self.vault.path.chmod(0o644)
        with self.assertRaises(PermissionError):
            self.open()
        self.vault.path.unlink()
        self.vault.path.symlink_to(self.root / "controller")
        with self.assertRaises(OSError):
            self.open()
