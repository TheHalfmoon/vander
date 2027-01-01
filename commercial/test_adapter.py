import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from commercial.adapter import Simulator, TRIAL, FEE, MONTH


class Rehearsal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "pilot.sim"
        self.post = Simulator(self.path).post

    def ready(self, p="test-1"):
        for i, action in enumerate(("consent-v1", "verify", "trial"), 1):
            self.assertEqual(self.post(p, i, action, 1)["status"], "ok")

    def test_decline_and_revocation(self):
        p = "test-1"
        self.assertEqual(self.post(p, 1, "verify", 1)["status"], "consent-required")
        self.post(p, 2, "consent-v1", 1)
        self.assertEqual(self.post(p, 3, "decline", 1)["status"], "declined")
        self.assertEqual(self.post(p, 4, "settle", 1, 1)["wallet"]["paid"], 0)
        self.post(p, 5, "verify", 2)
        self.post(p, 6, "trial", 2)
        self.post(p, 7, "reserve", 2, TRIAL)
        self.assertEqual(self.post(p, 8, "withdraw", 2)["wallet"]["held"], 0)
        self.assertEqual(self.post(p, 9, "reserve", 2, 1)["status"], "consent-required")
        self.post(p, 10, "consent-v1", 3)
        self.assertEqual(self.post(p, 11, "trial", 3)["status"], "already-granted")

    def test_projects_and_review(self):
        p = "test-1"
        self.ready()
        self.ready("test-2")
        self.post(p, 4, "reserve", 2, 200)
        self.post(p, 5, "finish", 3, 20, 4)
        self.post(p, 6, "dispute", 4)
        self.assertEqual(self.post(p, 7, "reserve", 4, 1)["status"], "suspended")
        self.assertEqual(self.post("test-2", 7, "reserve", 4, 1)["status"], "ok")
        self.assertEqual(self.post(p, 8, "clear", 5)["status"], "suspended")
        self.post(p, 9, "appeal", 6)
        self.assertEqual(self.post(p, 10, "clear", 6)["wallet"]["available"], TRIAL-20)

    def test_subscription_and_refund(self):
        self.ready()
        p = "test-1"
        self.assertEqual(self.post(p, 4, "subscribe", 1)["status"], "unavailable")
        self.post(p, 5, "settle", 2, 3*FEE)
        self.assertTrue(self.post(p, 6, "subscribe", 2)["wallet"]["subscribed"])
        self.assertEqual(self.post(p, 7, "subscribe", 3)["status"], "unavailable")
        self.assertFalse(self.post(p, 8, "refund", 2+MONTH, FEE)["wallet"]["subscribed"])
        self.assertEqual(self.post(p, 9, "refund", 2+MONTH, FEE+1)["status"], "unavailable")
        self.post(p, 10, "subscribe", 2+MONTH)
        self.assertFalse(self.post(p, 11, "cancel", 3+MONTH)["wallet"]["subscribed"])
        self.assertEqual(self.post(p, 12, "settle", 4+MONTH, 8*FEE)["status"], "exposure-limit")

    def test_race_and_restart(self):
        self.ready()
        p = "test-1"
        with ThreadPoolExecutor(4) as pool:
            rows = list(pool.map(lambda _: self.post(p, 4, "settle", 2, 10), range(8)))
            self.assertTrue(all(r == rows[0] for r in rows))
            attempts = list(pool.map(lambda i: self.post(p, i, "reserve", 3, TRIAL+10), range(5, 10)))
        self.assertEqual(sum(r["status"] == "ok" for r in attempts), 1)
        job = next(r["event"] for r in attempts if r["status"] == "ok")
        self.assertEqual(self.post(p, 10, "finish", 4, TRIAL+5, job)["wallet"]["paid"], 5)
        self.assertEqual(Simulator(self.path).post(p, 4, "settle", 2, 10), rows[0])
        with self.assertRaises(ValueError):
            self.post(p, 4, "settle", 2, 11)

    def test_expiry_and_corruption(self):
        self.ready()
        p = "test-1"
        self.post(p, 4, "reserve", 5, 2)
        self.assertEqual(self.post(p, 5, "finish", 4, 2, 4)["status"], "stale")
        self.post(p, 6, "reserve", 3605, 2)
        self.assertEqual(self.post(p, 7, "finish", 3605, 2, 4)["status"], "invalid-hold")
        with self.assertRaises(ValueError):
            self.post(p, 8, "settle", 3606, True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE events SET receipt=replace(receipt,'ok','bad') WHERE event=1")
        with self.assertRaises(RuntimeError):
            self.post(p, 8, "settle", 3606, 1)


if __name__ == "__main__":
    unittest.main()
