import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .store import Store


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "fixture.db"
        self.s = Store(self.path, lambda: self.now)
        self.addCleanup(self.s.close)
        self.w = self.s.create("a", seed=55)
        self.s.write("a", self.w, "dir/data", b"old")

    def count(self):
        return self.s.db.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]

    def fork(self, cp):
        return self.s.fork("a", cp, profile="fixture-v1")

    def test_copy_on_write_and_retention(self):
        cp = self.s.checkpoint("a", self.w, retention=50)
        first, second = self.fork(cp), self.fork(cp)
        self.assertEqual(self.count(), 1)
        with self.assertRaises(RuntimeError):
            self.s.write("a", cp, "dir/data", b"no")
        self.s.write("a", first, "dir/data", b"new")
        self.assertEqual(self.count(), 2)
        self.s.delete("a", self.w)
        self.now += 50
        self.assertEqual(self.s.sweep(), (1, 0))
        with self.assertRaises(LookupError):
            self.fork(cp)
        self.assertEqual(self.s.read("a", second, "dir/data"), b"old")
        self.assertEqual(self.s.read("a", first, "dir/data"), b"new")
        for _ in range(2):
            self.s.delete("a", first)
        self.assertEqual(self.s.sweep(), (0, 1))

    def test_tenant_scope(self):
        cp = self.s.checkpoint("a", self.w)
        other = self.s.create("b")
        self.s.write("b", other, "dir/data", b"old")
        self.assertEqual(self.count(), 2)
        with self.assertRaises(LookupError):
            self.s.fork("b", cp, profile="fixture-v1")
        self.s.delete("b", cp)
        self.fork(cp)

    def test_workload_and_stale_pause(self):
        self.assertEqual(self.s.protect("a", self.w, 300), 1300)
        self.now += 200
        self.assertEqual(self.s.idle("a", self.w)[0], "active")
        with self.assertRaises(RuntimeError):
            self.s.checkpoint("a", self.w)
        self.now = 1420
        state, revision = self.s.idle("a", self.w)
        self.assertEqual(state, "warn")
        self.now += 30
        self.assertEqual(self.s.idle("a", self.w)[0], "eligible")
        self.s.read("a", self.w, "dir/data")
        self.now += 150
        with self.assertRaises(RuntimeError):
            self.s.pause_idle("a", self.w, revision)
        self.s.pause_idle("a", self.w, self.s.idle("a", self.w)[1])
        with self.assertRaises(RuntimeError):
            self.s.resume("a", self.w, "wrong")
        self.assertEqual(self.s.resume("a", self.w, "fixture-v1"), 55)
        self.now = 4599
        self.assertEqual(self.s.protect("a", self.w, 300), 4600)
        self.now += 1
        with self.assertRaises(LookupError):
            self.s.idle("a", self.w)

    def test_abort_seal(self):
        self.s.db.execute("""CREATE TRIGGER reject BEFORE UPDATE OF manifest ON nodes
            BEGIN SELECT RAISE(ABORT,'disk pressure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.checkpoint("a", self.w)
        self.assertEqual(self.s.db.execute("SELECT count(*) FROM nodes").fetchone()[0], 1)
        self.assertEqual(self.s.read("a", self.w, "dir/data"), b"old")

    def test_corruption_blocks_gc_and_restore(self):
        cp = self.s.checkpoint("a", self.w)
        self.s.db.execute("DELETE FROM files WHERE id=?", (cp,))
        with self.assertRaises(RuntimeError):
            self.fork(cp)
        with self.assertRaises(RuntimeError):
            self.s.sweep()
        self.s.db.execute("UPDATE blobs SET bytes=?", (b"corrupt",))
        with self.assertRaises(RuntimeError):
            self.s.read("a", self.w, "dir/data")

    def test_bounds(self):
        for name in ("../secret", "/abs", "a//b", ".", "x"*257):
            with self.assertRaises(ValueError):
                self.s.write("a", self.w, name, b"")
        with self.assertRaises(ValueError):
            self.s.write("a", self.w, "ok", bytes(65537))
        self.now -= 1
        with self.assertRaises(RuntimeError):
            self.s.idle("a", self.w)

    def test_failed_access_records_expiry(self):
        self.now = 4600
        with self.assertRaises(LookupError):
            self.s.idle("a", self.w)
        self.now -= 1
        with self.assertRaisesRegex(RuntimeError, "clock regression"):
            self.s.idle("a", self.w)

    def test_parallel_forks(self):
        cp = self.s.checkpoint("a", self.w)

        def worker(i):
            s = Store(self.path, lambda: self.now)
            try:
                child = s.fork("a", cp, profile="fixture-v1")
                s.write("a", child, "dir/data", bytes([i]))
                return child
            finally:
                s.close()

        with ThreadPoolExecutor(4) as pool:
            children = list(pool.map(worker, range(8)))
        self.assertEqual([self.s.read("a", w, "dir/data") for w in children],
                         [bytes([i]) for i in range(8)])
