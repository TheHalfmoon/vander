import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from .adapter import Simulator
from .webhook import TestWebhook


@patch("socket.socket", side_effect=AssertionError("unexpected network"))
class ProcessorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "events.sim"
        self.secret = secrets.token_bytes(32)
        self.sim = Simulator(self.path)
        self.endpoint = self.open()
        for project in ("test-1", "test-2"):
            self.sim.post(project, 1, "consent-v1", 1)
            self.sim.post(project, 2, "verify", 2)
        self.endpoint.authorize("pi_test_A", "test-1", 200)
        self.endpoint.authorize("pi_test_B", "test-1", 300)
        self.endpoint.authorize("pi_test_C", "test-2", 300)

    def open(self):
        return TestWebhook(Simulator(self.path), "acct_test_example", self.secret, clock=lambda: 1000)

    def payload(self, event="one", intent="A", refund=None, cents=200, **extra):
        obj = dict(livemode=False, currency="usd", status="succeeded")
        if refund:
            obj.update(object="refund", id="re_test_" + refund, payment_intent="pi_test_" + intent, amount=cents)
        else:
            obj.update(object="payment_intent", id="pi_test_" + intent, amount_received=cents)
        obj.update(extra)
        return dict(id="evt_test_" + event, object="event", livemode=False, account="acct_test_example",
                    type="refund.created" if refund else "payment_intent.succeeded", data=dict(object=obj))

    def sign(self, data, stamp=1000):
        raw = data if type(data) is bytes else json.dumps(data).encode()
        digest = hmac.digest(self.secret, str(stamp).encode()+b"."+raw, "sha256").hex()
        return raw, f"t={stamp},v1={digest}"

    def send(self, *args, **kwargs):
        return self.endpoint.receive(*self.sign(self.payload(*args, **kwargs)))

    def test_signed_boundary(self, network):
        raw, sig = self.sign(self.payload())
        for pair in [(raw+b" ", sig), (raw, sig+",v1=invalid"), self.sign(self.payload(), 699),
                     self.sign(self.payload(), 1301), self.sign(self.payload(livemode=True)),
                     self.sign(dict(self.payload(), livemode=True)), self.sign(dict(self.payload(), account="other")),
                     self.sign(self.payload(status="pending")), self.sign(self.payload(currency="eur")),
                     self.sign(self.payload(cents=True)), self.sign(self.payload(cents=199)),
                     self.sign(self.payload(intent="Unknown")), self.sign(b'{"id":1,"id":2}')]:
            with self.assertRaises(ValueError):
                self.endpoint.receive(*pair)
        self.assertEqual(self.send()["wallet"]["paid"], 2_000_000)
        network.assert_not_called()

    def test_replay(self, network):
        with ThreadPoolExecutor(5) as pool:
            receipts = list(pool.map(lambda _: self.send(), range(10)))
        self.assertTrue(all(r == receipts[0] for r in receipts))
        self.endpoint = self.open()
        self.assertEqual(self.send("alias"), receipts[0])
        with self.assertRaisesRegex(ValueError, "delivery conflict"):
            self.send("one", "C", cents=300)
        with self.assertRaisesRegex(ValueError, "order conflict"):
            self.endpoint.authorize("pi_test_A", "test-2", 200)
        self.assertEqual(self.send("next", "C", cents=300)["wallet"]["paid"], 3_000_000)

    def test_refund_race_and_cap(self, network):
        with self.assertRaisesRegex(ValueError, "not settled"):
            self.send("early", refund="early")
        self.send()
        self.send("second", "B", cents=300)
        def attempt(name):
            try:
                return self.send(name, refund=name, cents=120)
            except ValueError as error:
                self.assertIn("refund exceeds", str(error))
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(attempt, ["red", "blue"]))
        self.assertEqual(results.count(None), 1)
        name = "red" if results[0] else "blue"
        self.endpoint = self.open()
        updated = dict(self.payload("update", refund=name, cents=120), type="refund.updated")
        self.assertEqual(self.endpoint.receive(*self.sign(updated))["wallet"]["refunded"], 1_200_000)
        with self.assertRaisesRegex(ValueError, "object conflict"):
            self.send("collision", "B", refund=name, cents=120)
        self.assertEqual(self.send("rest", refund="rest", cents=80)["wallet"]["paid"], 3_000_000)

    def test_atomic_failure_and_hold(self, network):
        with self.sim._transaction() as db:
            db.execute("CREATE TRIGGER fail BEFORE INSERT ON test_deliveries BEGIN SELECT raise(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.send()
        with self.sim._transaction() as db:
            db.execute("DROP TRIGGER fail")
            self.assertEqual(db.execute("SELECT count(*) FROM test_objects").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 4)
        self.send()
        self.sim.post("test-1", 3, "reserve", 1000, 20)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.send("refund", refund="all")
        self.sim.post("test-1", 4, "finish", 1000, 0, 3)
        self.assertEqual(self.send("refund", refund="all")["wallet"]["paid"], 0)
