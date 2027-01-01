import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from distribution import deletion, manage


@unittest.skipUnless(sys.platform == "linux", "VM schema requires Linux")
class Recovery(unittest.TestCase):
    def setUp(self):
        from control.microvm import SCHEMA
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "cell"
        self.ledger = self.root / "ledger"
        self.seed = deletion.initialize(self.ledger)
        self.old = self.root / "old"
        self.dest = self.root / "restored"
        with closing(sqlite3.connect(self.db)) as db, db:
            manage.initialize(db)
            db.executescript(SCHEMA)
            for action in ("UPDATE", "DELETE"):
                db.execute(f"""CREATE TRIGGER locked_vm_{action} BEFORE {action} ON vm_samples BEGIN SELECT RAISE(ABORT,'immutable'); END""")
            db.execute("DROP TABLE incident_appeals")
            if self._testMethodName != "test_guardian_before_appeals":
                db.execute("DROP TABLE vm_guardians")
            db.execute("INSERT INTO profile VALUES(1,'firecracker-dev')")
            db.execute("INSERT INTO settings VALUES(1,'{}')")
            db.execute("INSERT INTO tasks VALUES('trial','project','agent','org')")
            db.execute("INSERT INTO audit VALUES('historical',1,'operator','drain-vm','cell')")
            db.executemany("INSERT INTO credentials VALUES(?,?,'trial','read',1000,1)",
                           [('target','a'*64), ('other','b'*64)])
        manage.snapshot(self.db, self.old, vm=True)
        self.sha = manage.checksum(self.old)

    def test_guardian_before_appeals(self):
        self.restore(self.seed)
        with closing(sqlite3.connect(self.dest)) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("vm_guardians", tables)
            self.assertNotIn("incident_appeals", tables)

    def restore(self, head):
        manage.snapshot(self.old, self.dest, self.sha, vm=True, ledger=self.ledger, head=head)

    def test_historical_restore_preserves_unrelated_rows_and_later_tombstones(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("INSERT INTO credentials VALUES('later',?,'trial','read',1000,1)", ('c'*64,))
        first = deletion.erase(self.db, self.ledger, self.seed, "target")
        self.assertEqual(first, deletion.erase(self.db, self.ledger, first, "target"))
        head = deletion.erase(self.db, self.ledger, first, "later")
        with self.assertRaisesRegex(ValueError, "head mismatch"):
            self.restore(first)
        self.assertFalse(self.dest.exists())
        self.restore(head)
        self.assertEqual(self.sha, manage.checksum(self.old))
        with closing(sqlite3.connect(self.dest)) as db:
            self.assertEqual(dict(db.execute("SELECT id,digest FROM credentials")),
                             {"target": "erased/target", "other": "b"*64})
            self.assertEqual(db.execute("SELECT id FROM tasks").fetchall(), [("trial",)])
            self.assertEqual(db.execute("SELECT resource FROM audit ORDER BY happened").fetchall(),
                             [("cell",), (f"{self.sha}/{head}/1",)])
        with closing(sqlite3.connect(self.ledger)) as db:
            self.assertEqual(db.execute("SELECT credential FROM tombstones ORDER BY n").fetchall(),
                             [("target",), ("later",)])
            self.assertEqual(db.execute("SELECT applied FROM recoveries").fetchall(), [(1,)])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM tombstones")

    def test_reject_missing_or_rolled_back_authority(self):
        with self.assertRaises(ValueError):
            manage.snapshot(self.old, self.dest, self.sha, vm=True)
        old = self.ledger.read_bytes()
        head = deletion.erase(self.db, self.ledger, self.seed, "target")
        self.ledger.write_bytes(old)
        with self.assertRaisesRegex(ValueError, "head mismatch"):
            self.restore(head)
        self.ledger.unlink()
        with self.assertRaises(ValueError):
            self.restore(head)
        self.assertFalse(self.dest.exists())

    def test_empty_authority_cannot_stand_in_for_later_checkpoint(self):
        head = deletion.erase(self.db, self.ledger, self.seed, "target")
        self.ledger = self.root / "empty"
        deletion.initialize(self.ledger)
        with closing(sqlite3.connect(self.ledger)) as db, db:
            db.execute("INSERT OR REPLACE INTO origin VALUES(1,?)", (head,))
        with self.assertRaisesRegex(ValueError, "head mismatch"):
            self.restore(head)
        self.assertFalse(self.dest.exists())

    def test_transaction_failure_and_active_credential(self):
        with patch.object(deletion, "_audit", side_effect=OSError):
            with self.assertRaises(OSError):
                deletion.erase(self.db, self.ledger, self.seed, "target")
            with self.assertRaises(OSError):
                self.restore(self.seed)
        self.assertFalse(self.dest.exists())
        with closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute("SELECT digest FROM credentials WHERE id='target'").fetchone(), ('a'*64,))
            db.execute("UPDATE credentials SET revoked=0 WHERE id='target'")
        with self.assertRaisesRegex(ValueError, "Drain VM"):
            deletion.erase(self.db, self.ledger, self.seed, "target")
        with closing(sqlite3.connect(self.ledger)) as db:
            self.assertEqual(db.execute("SELECT * FROM tombstones").fetchall(), [])
