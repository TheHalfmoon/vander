"""SQLite reconciliation exercises without launching a guest."""
from pathlib import Path
import tempfile
import unittest

from . import ledger_scan as scan
from .store import Problem, Store, uid


class Reconcile(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/"ledger"
        self.owner = uid()
        self.store = Store(self.path, self.owner)
        with self.store.tx() as db:
            scan.install(db)
            db.execute("INSERT INTO boxes VALUES('a','demo-task','TERMINATED',1,1,1,NULL,NULL)")
            db.executemany("INSERT INTO budgets(id,cap) VALUES(?,1000000)",
                           ((k,) for k in ("box/a","period/demo-org/2026-01-01","period/demo-org/2026-01")))

    def complete(self):
        for i in range(100):
            with self.store.tx() as db:
                if scan.advance(db):
                    scan.verified(db)
                    return i + 1
        self.fail("unbounded reconciliation")

    def test_large_restart(self):
        n = 8193
        with self.store.tx() as db:
            db.executemany("INSERT INTO movements VALUES('a',?,'2026-01-01',1,2)",
                           ((i,) for i in range(n)))
            db.execute("UPDATE budgets SET held=?,spent=?", (n, 2*n))
            db.executemany("INSERT INTO budgets(id,cap) VALUES(?,1)", ((str(i),) for i in range(n)))
        for _ in range(2):
            with self.store.tx() as db:
                self.assertFalse(scan.advance(db))
        with self.assertRaises(InterruptedError), self.store.tx() as db:
            self.assertFalse(scan.advance(db))
            raise InterruptedError
        self.store = Store(self.path, self.owner, bootstrap=False)
        with self.store.tx() as db:
            scan.install(db)
            self.assertEqual(db.execute("SELECT last_seq FROM ledger_scan").fetchone()[0], scan.BATCH-1)
            self.assertEqual(db.execute("SELECT spent FROM ledger_totals WHERE id='box/a'").fetchone()[0],
                             scan.BATCH*2)
        self.assertGreater(self.complete(), 60)
        with self.store.tx() as db:
            db.execute("UPDATE boxes SET touched=2")
            scan.verified(db)
            db.execute("UPDATE budgets SET spent=1 WHERE id='999'")
            with self.assertRaisesRegex(Problem, "RECONCILIATION_PENDING"):
                scan.verified(db)
        with self.assertRaisesRegex(Problem, "ACCOUNTING_MISMATCH"):
            self.complete()

    def test_restart_after_change(self):
        with self.store.tx() as db:
            db.executemany("INSERT INTO movements VALUES('a',?,'2026-01-01',0,0)",
                           ((i,) for i in range(scan.BATCH)))
        for _ in range(2):
            with self.store.tx() as db:
                self.assertFalse(scan.advance(db))
        with self.store.tx() as db:
            db.execute("INSERT INTO movements VALUES('a',-1,'2026-01-01',1,0)")
            self.assertEqual(db.execute("SELECT phase FROM ledger_scan").fetchone()[0], "clear")
        with self.assertRaisesRegex(Problem, "ACCOUNTING_MISMATCH"):
            self.complete()
        with self.store.tx() as db:
            db.execute("UPDATE budgets SET held=1")
        self.complete()
        with self.store.tx() as db:
            db.execute("UPDATE tasks SET agent='elsewhere'")
        with self.assertRaisesRegex(Problem, "ACCOUNTING_MISMATCH"):
            self.complete()

    def test_net_zero_without_budget(self):
        with self.store.tx() as db:
            db.execute("INSERT INTO movements VALUES('a',1,'2026-01-01',0,0)")
            db.execute("DELETE FROM budgets WHERE id='box/a'")
        with self.assertRaisesRegex(Problem, "ACCOUNTING_MISMATCH"):
            self.complete()
