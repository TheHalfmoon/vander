import base64
import concurrent.futures
import json
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from control import team
from control.service import Service, Problem
from control.operator import provision
from .bridge import Bridge


def encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=")


class Login(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.time = 500
        self.service = Service(self.root / "control", secrets.token_hex(32), clock=lambda: self.time)
        provision(self.service, "work", "second", "worker", "tenant", 5000)
        team.assign(self.service, "demo", "alice", "observer")
        team.assign(self.service, "second", "staff", "developer")
        self.key = Ed25519PrivateKey.generate()
        self.args = (self.service, self.root / "trust", "https://sso.internal", "lab",
                     self.key.public_key().public_bytes_raw(),
                     {("employee", "demo"): "alice", ("employee", "second"): "staff"})
        self.bridge = Bridge(*self.args)
        self.nonce = self.bridge.challenge("employee", "demo", "demo-task")

    def token(self, key=None, alg="EdDSA", **changes):
        data = dict(iss="https://sso.internal", aud="lab", sub="employee", project="demo",
                    task="demo-task", nonce=self.nonce, jti=secrets.token_hex(16),
                    iat=500, exp=610, amr=["pwd", "otp"])
        data.update(changes)
        header = dict(alg=alg, typ="vander-login+jwt")
        msg = b".".join(encode(json.dumps(obj).encode()) for obj in (header, data))
        return (msg + b"." + encode((key or self.key).sign(msg))).decode()

    @patch("socket.socket", side_effect=AssertionError("network"))
    def test_scope_and_disable(self, network):
        scoped = self.bridge.exchange(self.token(), self.nonce)
        self.assertEqual(self.service.request("GET", "/v1/system", scoped["token"])[1]["project"], "demo")
        with self.assertRaisesRegex(Problem, "SCOPE"):
            self.service.request("POST", "/v1/sandboxes", scoped["token"], key="denied")
        other = self.bridge.challenge("employee", "second", "work")
        second = self.bridge.exchange(self.token(project="second", task="work", nonce=other), other)
        pending = self.bridge.challenge("employee", "demo", "demo-task")
        self.bridge.disable("employee")
        for key in (scoped, second):
            with self.assertRaisesRegex(Problem, "AUTH"):
                self.service.request("GET", "/v1/system", key["token"])
        with self.assertRaises(PermissionError):
            Bridge(*self.args).challenge("employee", "demo", "demo-task")
        with self.assertRaises(PermissionError):
            self.bridge.exchange(self.token(nonce=pending), pending)
        network.assert_not_called()

    def test_rejected_claims(self):
        for change in [dict(iss="https://other.internal"), dict(aud="other"), dict(amr=["pwd"]),
                       dict(amr=["pwd", "pwd"]), dict(sub="unknown"), dict(project="second"),
                       dict(task="work"), dict(alg="none"), dict(iat=501), dict(exp=500),
                       dict(exp=621), dict(exp=True), dict(role="lead"), dict(nonce="other"),
                       dict(key=Ed25519PrivateKey.generate())]:
            with self.subTest(change=list(change)), self.assertRaises(PermissionError):
                self.bridge.exchange(self.token(**change), self.nonce)
        with self.assertRaises(PermissionError):
            self.bridge.exchange(self.token(), "wrong")
        with self.assertRaises(PermissionError):
            self.bridge.challenge("unknown", "demo", "demo-task")
        with self.assertRaises(PermissionError):
            Bridge(*self.args[:-1], {("employee", "demo"): "admin"})
        with self.assertRaises(PermissionError):
            Bridge(Service(self.root / "other", secrets.token_hex(32)), *self.args[1:])

    def test_race_and_restart(self):
        jti = secrets.token_hex(16)
        token = self.token(jti=jti)
        def request(_):
            try:
                return "token" in self.bridge.exchange(token, self.nonce)
            except PermissionError:
                return False
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(request, range(4))), 1)
        reopened = Bridge(*self.args)
        with self.assertRaises(PermissionError):
            reopened.exchange(token, self.nonce)
        nonce = reopened.challenge("employee", "demo", "demo-task")
        with self.assertRaises(PermissionError):
            reopened.exchange(self.token(nonce=nonce, jti=jti), nonce)

    def test_membership_gate(self):
        team.assign(self.service, "demo", "alice", "disabled")
        with self.assertRaisesRegex(Problem, "MEMBERSHIP"):
            self.bridge.exchange(self.token(), self.nonce)
        cross = self.bridge.challenge("employee", "second", "demo-task")
        with self.assertRaisesRegex(Problem, "TASK"):
            self.bridge.exchange(self.token(nonce=cross, project="second"), cross)
