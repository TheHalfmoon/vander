import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from commercial.adapter import Simulator, TRIAL
from commercial.handoff import finish_trial
from control.service import Service
from control.store import Problem, day, uid


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.sim = Simulator(folder / "wallet.sim")
        for i, action in enumerate(("consent-v1", "verify", "trial"), 1):
            self.sim.post("test-1", i, action, i)
        self.sim.post("test-1", 4, "reserve", 4, 500)
        self.now = 1800000000
        self.s = Service(folder / "cell.db", uid(), clock=lambda: self.now)
        spec = dict(task="demo-task", project="demo", ttl_s=600, scopes=["read","run","stop"])
        self.key = self.s.request("POST", "/v1/keys", self.s.owner, spec, uid())[1]
        self.token = self.key["token"]
        create = dict(task="demo-task", template="python-v1", ttl_s=300, budget_u=500)
        self.bid = self.s.request("POST", "/v1/sandboxes", self.token, create, uid())[1]["resource"]
        self.path = "/v1/sandboxes/" + self.bid
        self.s.request("POST", self.path + "/commands", self.token,
                       dict(argv=["echo","fixture"], timeout_s=1), uid(), '"1"')

    def finish(self, event=5):
        return finish_trial(self.sim, self.s, self.token, job=4, event=event, at=5)

    def refund(self, value):
        with self.s.tx() as db:
            self.s.refund(db, self.bid, day(self.now), value, uid())

    def test_net_and_concurrent_retry(self):
        with self.assertRaisesRegex(Problem, "RECEIPT_PENDING"):
            self.finish()
        self.s.request("DELETE", self.path, self.token, key=uid())
        self.refund(2)
        self.assertEqual(self.s.request("GET", "/v1/balance", self.token)[1]["spent_u"], 12)
        with ThreadPoolExecutor(4) as pool:
            rows = list(pool.map(lambda _: self.finish(), range(8)))
        self.assertEqual(rows[0]["wallet"]["promo"], TRIAL - 10)
        self.assertEqual(rows[0]["wallet"]["completed"], 1)
        self.sim = Simulator(self.sim.path)
        self.assertEqual(rows, [self.finish()] * 8)
        with self.assertRaises(ValueError):
            self.finish(6)
        self.refund(1)
        with self.assertRaises(ValueError):
            self.finish()

    def test_authentication_and_hold(self):
        self.s.request("DELETE", self.path, self.token, key=uid())
        with self.assertRaisesRegex(ValueError, "invalid-hold"):
            finish_trial(self.sim, self.s, self.token, job=8, event=5, at=5)
        self.finish()
        self.s.request("DELETE", "/v1/keys/" + self.key["id"], self.s.owner, key=uid())
        with self.assertRaisesRegex(Problem, "AUTH"):
            self.finish()

    def test_other_task(self):
        with self.s.tx() as db:
            self.s.seed(db, "other", "demo", "demo-agent", "demo-org", 1000)
        spec = dict(task="other", project="demo", ttl_s=600, scopes=["read"])
        self.token = self.s.request("POST", "/v1/keys", self.s.owner, spec, uid())[1]["token"]
        with self.assertRaisesRegex(ValueError, "wrong scope"):
            self.finish()
