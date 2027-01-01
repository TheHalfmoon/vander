"""Only local HTTP sockets and generated synthetic event material."""
import hashlib
import hmac
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
from unittest.mock import patch

from .adapter import Simulator
from .stripe_sandbox import StripeSandbox


class Transport(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.sim = Simulator(Path(tmp)/"fixture.sim")
        self.secret = secrets.token_bytes(32)
        self.key = "rk_test_" + secrets.token_hex(16)
        self.intent = "pi_ABC"
        self.account = "acct_local"
        self.payment = dict(id=self.intent, object="payment_intent", livemode=False,
                            currency="usd", amount=200, amount_received=200, status="succeeded")
        self.refund = dict(id="re_A", object="refund", payment_intent=self.intent,
                           currency="usd", amount=50, status="succeeded")
        self.case = dict(id="dp_1", object="dispute", payment_intent=self.intent, livemode=False,
                         currency="usd", amount=100, status="lost")
        self.replies = {
            "/v1/payment_intents/pi_ABC": self.payment,
            "/v1/refunds?payment_intent=pi_ABC&limit=100": dict(object="list", has_more=False, data=[]),
            "/v1/disputes?payment_intent=pi_ABC&limit=100": dict(object="list", has_more=False, data=[])}
        self.codes = []
        self.calls = []
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                fixture.calls.append(self.path)
                if (self.path not in fixture.replies
                        or self.headers.get("Authorization") != "Bearer " + fixture.key
                        or self.headers.get("Stripe-Account") != fixture.account):
                    self.send_error(403)
                    return
                payload = json.dumps(fixture.replies[self.path]).encode()
                self.send_response(fixture.codes.pop(0) if fixture.codes else 200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        server = self.enterContext(HTTPServer(("127.0.0.1", 0), Handler))
        thread = threading.Thread(target=server.serve_forever, args=(.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

        def local(host, *, timeout, context):
            self.assertEqual(host, "api.stripe.com")
            self.assertTrue(context.check_hostname)
            return http.client.HTTPConnection(*server.server_address, timeout=timeout)
        self.enterContext(patch("http.client.HTTPSConnection", side_effect=local))
        self.gateway = self.reopen()
        self.sim.post("test-1", 1, "consent-v1", 1)
        self.sim.post("test-1", 2, "verify", 2)
        self.gateway.authorize(self.intent, "test-1", 200)

    def reopen(self):
        return StripeSandbox(self.sim, self.account, self.secret, self.key,
                             sandbox=True, clock=lambda: 20)

    def deliver(self, event, kind, obj, account=None, signed=True):
        raw = json.dumps(dict(id="evt_"+event, type=kind, object="event", livemode=False,
                              account=account or self.account, data=dict(object=obj))).encode()
        mac = hmac.digest(self.secret, b"20." + raw, hashlib.sha256).hex()
        return self.gateway.receive(raw if signed else raw+b" ", "t=20,v1="+mac)

    def test_failed_binding(self):
        self.replies["/v1/subscriptions/sub_AB"] = dict(id="sub_AB",object="subscription",
            customer="cus_A",livemode=False,status="active")
        with self.assertRaisesRegex(ValueError,"invalid subscription"):
            self.gateway.subscription(self.intent,"cus_B","sub_AB")
        self.assertEqual(self.reopen().subscription(self.intent,"cus_A","sub_AB")["status"],"active")

    def test_subscription(self):
        obj = dict(id="sub_AB",object="subscription",customer="cus_A",livemode=False)
        self.replies["/v1/subscriptions/sub_AB"] = obj
        observe = lambda: self.gateway.subscription(self.intent,"cus_A","sub_AB")
        prior = None
        for status in ("trialing","active","past_due","active","canceled"):
            obj["status"] = status
            value = observe()
            self.assertEqual((value["previous"],value["status"],value["collectible"]),(prior,status,False))
            prior = status
        self.gateway = self.reopen()
        obj["status"] = "active"
        with self.assertRaisesRegex(ValueError,"terminal"):
            observe()
        with self.assertRaisesRegex(ValueError,"conflict"):
            self.gateway.subscription(self.intent,"cus_B","sub_AB")
        obj["livemode"] = True
        with self.assertRaisesRegex(ValueError,"invalid subscription"):
            observe()
        self.sim.post("test-1",3,"withdraw",21)
        with self.assertRaisesRegex(ValueError,"consent"):
            observe()

    def settle(self):
        return self.deliver("payment", "payment_intent.succeeded", self.payment)

    def test_delayed_recovery_and_dispute(self):
        self.replies["/v1/refunds?payment_intent=pi_ABC&limit=100"]["data"] = [self.refund]
        self.replies["/v1/disputes?payment_intent=pi_ABC&limit=100"]["data"] = [self.case]
        self.codes = [503]
        report = self.gateway.refresh(self.intent)
        self.assertEqual((report["status"], len(report["missing"]), len(self.calls)), ("pending", 4, 4))
        with self.assertRaisesRegex(ValueError, "not settled"):
            self.deliver("refund", "refund.created", self.refund)
        self.gateway = self.reopen()
        self.assertEqual(self.settle(), self.settle())
        self.assertTrue(self.sim.post("test-1", 3, "subscribe", 20)["wallet"]["subscribed"])
        self.deliver("refund", "refund.created", self.refund)
        self.deliver("open", "charge.dispute.created", dict(self.case, status="needs_response"))
        self.assertEqual(self.gateway.compare(self.intent)["status"], "pending")
        receipt = self.deliver("close", "charge.dispute.closed", self.case)
        self.assertFalse(receipt["wallet"]["subscribed"])
        self.assertEqual(receipt["wallet"]["shortfall"], 500000)
        report = self.reopen().compare(self.intent)
        self.assertEqual((report["status"], report["missing"], len(self.calls)), ("matched", [], 4))
        self.assertFalse(report["collectible"])
        self.refund["amount"] = 49
        self.assertEqual(self.gateway.refresh(self.intent)["status"], "conflict")

    def test_new_attempt_fences_old_result(self):
        self.settle()
        self.assertEqual(self.gateway.refresh(self.intent)["status"], "matched")
        self.codes = [302]
        with self.assertRaises(ValueError):
            self.gateway.refresh(self.intent)
        self.assertEqual(self.reopen().compare(self.intent)["status"], "pending")
        self.codes = [429]*3
        with self.assertRaises(ConnectionError):
            self.gateway.refresh(self.intent)
        self.assertEqual(len(self.calls), 7)
        self.assertEqual(self.gateway.refresh(self.intent)["sequence"], 4)

    def test_reject_live_or_malformed(self):
        for key, sandbox in ((self.key, False), ("rk_live_"+"x"*20, True), (self.key, 1)):
            with self.assertRaises(ValueError):
                StripeSandbox(self.sim, self.account, self.secret, key, sandbox=sandbox)
        for intent in ("pi_A/other", "pi_unknown"):
            with self.assertRaises(ValueError):
                self.gateway.refresh(intent)
        self.assertFalse(self.calls)
        for options in (dict(account="acct_other"), dict(signed=False)):
            with self.assertRaises(ValueError):
                self.deliver("payment", "payment_intent.succeeded", self.payment, **options)
        self.payment["livemode"] = True
        with self.assertRaises(ValueError):
            self.settle()
        with self.assertRaises(ValueError):
            self.gateway.refresh(self.intent)
        self.payment["livemode"] = False
        self.replies["/v1/refunds?payment_intent=pi_ABC&limit=100"]["has_more"] = True
        with self.assertRaises(ValueError):
            self.gateway.refresh(self.intent)
        self.assertEqual(len(self.sim.history("test-1")), 2)

    def test_processing_and_consent(self):
        self.payment["status"] = "processing"
        self.assertEqual(self.gateway.refresh(self.intent)["status"], "pending")
        self.payment["status"] = "succeeded"
        self.sim.post("test-1", 3, "withdraw", 19)
        with self.assertRaisesRegex(ValueError, "consent changed"):
            self.settle()
        self.assertEqual(self.gateway.refresh(self.intent)["status"], "pending")
