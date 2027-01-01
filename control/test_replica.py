"""Revocation on independently opened controllers sharing one authoritative store."""
from pathlib import Path
import tempfile
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from enterprise.bridge import Bridge
from . import team
from .operator import provision
from .service import Service
from .store import uid, Problem


class Replicas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.admin = Service(self.root / "db", uid())
        self.peer = Service(self.admin.path, self.admin.owner, bootstrap=False)

    def test_disable_across_enrollments(self):
        provision(self.admin, "work", "second", "agent", "org", 10000)
        team.assign(self.admin, "demo", "alice", "developer")
        team.assign(self.admin, "second", "staff", "observer")
        args = (self.root / "trust", "https://issuer.test", "local",
                Ed25519PrivateKey.generate().public_key().public_bytes_raw(),
                {("employee", "demo"): "alice", ("employee", "second"): "staff"})
        a, b = Bridge(self.admin, *args), Bridge(self.peer, *args)
        start = ("employee", "demo", "demo-task")
        b.challenge(*start)
        token = team.issue(self.admin, "demo", "alice", "demo-task", uid())["token"]
        other = team.issue(self.admin, "second", "staff", "work", uid())["token"]
        spec = dict(task="demo-task", ttl_s=120, budget_u=500, template="python-v1")
        request = ("POST", "/v1/sandboxes", token, spec, uid())
        ticket = self.peer.request(*request)[1]
        with self.assertRaisesRegex(Problem, "NOT_FOUND"):
            self.peer.request("GET", "/v1/sandboxes/" + ticket["resource"], other)
        a.disable("employee")
        with self.assertRaises(PermissionError):
            b.challenge(*start)
        with self.assertRaisesRegex(Problem, "AUTH"):
            self.peer.request(*request)
        for key in (token, other):
            with self.assertRaisesRegex(Problem, "AUTH"):
                self.peer.request("GET", "/v1/system", key)
        with self.assertRaisesRegex(Problem, "MEMBERSHIP"):
            team.issue(self.peer, "demo", "alice", "demo-task", uid())

    def test_rotation_on_peer(self):
        verify_rotation(self, self.admin, self.peer)


def verify_rotation(case, admin, peer):
    key = admin.request("POST", "/v1/keys", admin.owner, dict(
        task="demo-task", project="demo", scopes=["read"], ttl_s=600), uid())[1]
    peer.request("GET", "/v1/system", key["token"])
    rotate = ("POST", "/v1/keys/" + key["id"] + "/rotate", admin.owner, {}, uid())
    new = admin.request(*rotate)[1]
    with case.assertRaisesRegex(Problem, "KEY_ALREADY_ISSUED"):
        peer.request(*rotate)
    with case.assertRaisesRegex(Problem, "AUTH"):
        peer.request("GET", "/v1/system", key["token"])
    peer.request("GET", "/v1/system", new["token"])
    with case.assertRaisesRegex(Problem, "SCOPE"):
        peer.request("POST", "/v1/sandboxes", new["token"], key=uid())
    admin.request("DELETE", "/v1/keys/" + new["id"], admin.owner, key=uid())
    with case.assertRaisesRegex(Problem, "AUTH"):
        peer.request("GET", "/v1/system", new["token"])
