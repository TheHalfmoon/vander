import tempfile
from pathlib import Path
import unittest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from control.evidence import archive
from control.service import Service
from control.store import Problem, day, uid
from .reconcile import ROLES, message, reconcile


class Compare(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.task = "demo-task"
        self.secret = uid().encode()
        self.signers = {k: Ed25519PrivateKey.generate() for k in ROLES}
        self.keys = {k: s.public_key().public_bytes_raw() for k, s in self.signers.items()}
        self.rates = dict(tariff="old", cpu_u_per_hour=25000, ram_u_per_gib_hour=8000,
                          stored_u_per_gib_hour=150)
        self.prices = {"from": "2027-01-01", "until": "2028-01-01", "rates": self.rates}
        now = 1800000000
        s = self.s = Service(Path(root.name)/"ledger", uid(), prices=self.rates, clock=lambda: now)
        token = s.request("POST", "/v1/keys", s.owner, dict(
            task=self.task, project="demo", scopes=["run", "read", "stop"], ttl_s=600), uid())[1]["token"]
        bid = s.request("POST", "/v1/sandboxes", token, dict(
            task=self.task, template="python-v1", ttl_s=300, budget_u=500), uid())[1]["resource"]
        path = "/v1/sandboxes/" + bid
        op = s.request("POST", path+"/commands", token, dict(
            argv=["echo", "fixture"], timeout_s=1), uid(), '"1"')[1]["id"]
        s.request("DELETE", path, token, key=uid())
        self.original = archive(s, self.task, self.secret)["version"]
        with s.tx() as db:
            for _ in range(2):
                s.refund(db, bid, day(now), 2, "correction", op)
        self.version = archive(s, self.task, self.secret)["version"]
        # Pinned fixture values derived from the command contract, never read from the ledger.
        common = dict(box=bid, day=day(now))
        self.meter = dict(common, id=op, backend="simulation", cpu=500000, ram=4096000000, stored=0)
        self.sale = dict(common, id=op, currency="USD-micro", amount=12, live=False,
                         status="succeeded", allocations={})
        self.refund = dict(self.sale, id="refund/correction", amount=-2, allocations={op: 2})

    def sign(self, role, record):
        raw = message(role, self.task, self.version, record)
        return dict(data=record, signature=self.signers[role].sign(raw))

    def event(self, name, value, role="processor"):
        return role, self.sign(role, dict(event=name, value=value))

    def check(self, *events):
        return reconcile(self.s, self.task, self.version, self.secret, self.keys,
                         self.sign("prices", self.prices), events)

    def test_original_correction_and_late_delivery(self):
        version = self.version
        self.version = self.original
        sale = self.event("1", self.sale)
        sample = self.event("2", self.meter, "meter")
        self.assertEqual(self.check(sample, sale)["settled_u"], 12)
        self.version = version
        with self.assertRaisesRegex(Problem, "SOURCE"):
            self.check(sale)
        sale = self.event("1", self.sale)
        sample = self.event("2", self.meter, "meter")
        refund = self.event("3", self.refund)
        self.assertEqual(self.check(sale, sample)["missing"], [("processor", "refund/correction")])
        self.assertEqual(self.check(sale, refund)["status"], "pending")
        result = self.check(refund, refund, sample, sale)
        self.assertEqual(result["digest"], self.check(sale, sample, refund)["digest"])
        self.assertEqual((result["status"], result["gross_u"], result["settled_u"],
                          result["retries"], result["collectible"]), ("matched", 12, 10, 1, False))

    def test_reused_event_dictionaries(self):
        sample = self.event("2", self.meter, "meter")
        sale = self.event("1", self.sale)
        refund = self.event("3", self.refund)
        expected = self.check(sample, sale, refund)

        def stream():
            yield sample
            sample[1]["data"]["value"]["cpu"] = 0
            yield sale
            yield refund

        actual = reconcile(self.s, self.task, self.version, self.secret, self.keys,
                           self.sign("prices", self.prices), stream())
        self.assertEqual(actual, expected)
        self.prices["from"] = "2027-02-31"
        with self.assertRaisesRegex(Problem, "TARIFF_DATE"):
            self.check()

    def test_conflicts(self):
        sale = self.event("1", self.sale)
        for wrong in (dict(self.sale, amount=10), dict(self.sale, live=True),
                      dict(self.refund, allocations={}), dict(self.sale, status="pending")):
            with self.assertRaisesRegex(Problem, "MISMATCH"):
                self.check(self.event("2", wrong))
        with self.assertRaisesRegex(Problem, "MISMATCH"):
            self.check(self.event("3", dict(self.meter, cpu=499999), "meter"))
        with self.assertRaisesRegex(Problem, "DUPLICATE"):
            self.check(sale, self.event("2", self.sale))
        with self.assertRaisesRegex(Problem, "CONFLICT"):
            self.check(sale, self.event("1", self.refund))
        self.prices["until"] = "2027-01-02"
        with self.assertRaisesRegex(Problem, "TARIFF_DATE"):
            self.check()
        self.prices["rates"] = dict(self.rates, tariff="current")
        with self.assertRaisesRegex(Problem, "TARIFF"):
            self.check()
        self.keys["meter"] = self.keys["processor"]
        with self.assertRaisesRegex(Problem, "KEYS"):
            self.check()
