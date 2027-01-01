"""Local usage journal faults, independent of Linux and the controller."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import intervals
from .store import Problem


class Journal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "usage.db"
        self.key = Ed25519PrivateKey.generate()
        self.root = intervals.create(self.path, self.key)
        self.clock = patch("control.intervals.time.time_ns", return_value=11_000_000_000)
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)

    def write(self, op="A", start=10, key=None, **changes):
        fields = dict(binding=dict(operation=op, box="box", task="task", lease="lease-" + op,
                                   issued=10, deadline=14),
                      stats=dict(cpu_us=523, wall_us=12000, peak_kib=2308, exit_code=0),
                      storage=32, started_ns=start*10**9, ended_ns=start*10**9+12000000,
                      boot="boot1")
        return intervals.append(self.path, self.root, key or self.key, **(fields | changes))

    def edit(self, sql):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(sql)

    def test_prelease_rejection(self):
        with self.assertRaisesRegex(Problem, "INTERVAL_WINDOW"):
            self.write(start=9)
        self.assertEqual(self.write()["sequence"], 1)

    def test_rotation_retires_old_signer_and_preserves_history(self):
        first = self.write()
        other = Ed25519PrivateKey.generate()
        second = intervals.rotate(self.path, self.root, self.key, other)
        self.assertEqual(intervals.recover(self.path, self.root), second)
        self.now.return_value += 10**9
        with self.assertRaisesRegex(Problem, "INTERVAL_KEY"):
            self.write("B", 11)
        with self.assertRaisesRegex(Problem, "INTERVAL_RETIRED"):
            intervals.rotate(self.path, self.root, other, self.key)
        tip = self.write("B", 11, other, boot="boot2")
        rows = intervals.verify(self.path, self.root, tip)
        self.assertEqual([(r["sequence"], r["boot"]) for r in rows], [(1, "boot1"), (3, "boot2")])
        with self.assertRaisesRegex(Problem, "INTERVAL_CHECKPOINT"):
            intervals.verify(self.path, self.root, first)
        with self.assertRaisesRegex(Problem, "INTERVAL_SIGNATURE"):
            intervals.verify(self.path, intervals._public(other), tip)
        self.edit("DELETE FROM events WHERE seq=2")
        with self.assertRaises(Problem):
            intervals.recover(self.path, self.root)

    def test_missing_tail_blocks_recovery_and_fork(self):
        self.write()
        self.edit("DELETE FROM events")
        with self.assertRaisesRegex(Problem, "INTERVAL_ANCHOR"):
            intervals.recover(self.path, self.root)
        with self.assertRaisesRegex(Problem, "INTERVAL_ANCHOR"):
            self.write("B")

    def test_external_checkpoint_detects_rollback_of_both_files(self):
        self.write()
        files = (self.path, Path(str(self.path) + ".head"))
        snapshot = {p: p.read_bytes() for p in files}
        self.now.return_value += 10**9
        tip = self.write("B", 11)
        for path, contents in snapshot.items():
            path.write_bytes(contents)
        with self.assertRaisesRegex(Problem, "INTERVAL_CHECKPOINT"):
            intervals.verify(self.path, self.root, tip)

    def test_missing_anchor_is_never_recreated(self):
        self.write()
        anchor = Path(str(self.path) + ".head")
        anchor.unlink()
        with self.assertRaises(sqlite3.OperationalError):
            intervals.recover(self.path, self.root)
        self.assertFalse(anchor.exists())

    def test_missing_middle(self):
        self.write()
        self.now.return_value += 10**9
        self.write("B", 11)
        self.edit("DELETE FROM events WHERE seq=1")
        with self.assertRaisesRegex(Problem, "INTERVAL_CHAIN"):
            intervals.recover(self.path, self.root)

    def test_duplicate_serialized(self):
        def submit(_):
            try:
                return self.write()
            except Problem as exc:
                return exc.body["code"]
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(submit, range(2)))
        tip = intervals.recover(self.path, self.root)
        self.assertCountEqual(results, [tip, "INTERVAL_REPLAY"])
        self.assertEqual(tip["sequence"], 1)
        self.edit("INSERT INTO events SELECT 2,payload,signature FROM events")
        with self.assertRaisesRegex(Problem, "INTERVAL_CHAIN"):
            intervals.verify(self.path, self.root, tip)

    def test_modified_usage(self):
        tip = self.write()
        self.edit("UPDATE events SET payload=CAST(replace(CAST(payload AS TEXT),'523','524') AS BLOB)")
        with self.assertRaisesRegex(Problem, "INTERVAL_SIGNATURE"):
            intervals.verify(self.path, self.root, tip)

    def test_inconsistent_delayed_and_replayed(self):
        tip = self.write()
        for changes in (dict(start=10), dict(ended_ns=11*10**9-1),
                        dict(ended_ns=11*10**9+30000000), dict(storage=True),
                        dict(binding=dict(operation="B", lease="lease-A", task="t", box="b", issued=10, deadline=14))):
            self.now.return_value = 12*10**9
            with self.subTest(changes=changes), self.assertRaises(Problem):
                self.write("B", **({"start": 11} | changes))
        self.now.return_value = 10*10**9
        with self.assertRaisesRegex(Problem, "INTERVAL_CLOCK"):
            self.write("B", 9)
        self.now.return_value = 14*10**9
        with self.assertRaisesRegex(Problem, "INTERVAL_WINDOW"):
            self.write("B", 11)
        self.assertEqual(intervals.recover(self.path, self.root), tip)

    def test_interruption_and_lost_response(self):
        # Exit after both writes, just before COMMIT, then after COMMIT.
        program = """
import os, sys
from contextlib import contextmanager
from control import intervals
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
path, phase = sys.argv[1:]
key = Ed25519PrivateKey.from_private_bytes(sys.stdin.buffer.read())
original = intervals._transaction
@contextmanager
def fault(*args):
    with original(*args) as db:
        yield db
        if phase == "before":
            os._exit(33)
    os._exit(34)
intervals._transaction = fault
intervals.time.time_ns = lambda: 12*10**9
intervals.append(path, intervals._public(key), key,
                 dict(operation="test", task="task", box="box", lease="l", issued=10, deadline=14),
                 dict(cpu_us=523, wall_us=12000, peak_kib=2308, exit_code=0),
                 32, 11*10**9, 11*10**9+12000000, "boot1")
"""
        first = self.write()
        for phase, code in (("before", 33), ("after", 34)):
            proc = subprocess.run([sys.executable, "-B", "-c", program, self.path, phase],
                                  cwd=Path(__file__).resolve().parents[1],
                                  input=self.key.private_bytes_raw(), timeout=15)
            self.assertEqual(proc.returncode, code)
            recovered = intervals.recover(self.path, self.root)
            if phase == "before":
                self.assertEqual(recovered, first)
            else:
                rows = intervals.verify(self.path, self.root, recovered)
                self.assertEqual([r["binding"]["operation"] for r in rows], ["A", "test"])
                self.now.return_value = 12*10**9
                with self.assertRaisesRegex(Problem, "INTERVAL_REPLAY"):
                    self.write("test", 11)
