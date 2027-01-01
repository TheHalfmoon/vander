from dataclasses import replace
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .operator import Operator, Policy, Release, digest, Inventory, plan


class Disconnected(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "cell.sqlite"
        self.secrets = [Ed25519PrivateKey.generate() for _ in range(2)]
        self.keys = tuple(k.public_key().public_bytes_raw() for k in self.secrets)
        self.policy = Policy("tenant", "cell-a", "10.0.1.0/24", "https://login.internal",
                             "operators", "reviewers", "customer-key")
        self.admin = self.policy.issuer, self.policy.account, self.policy.operators
        self.reader = self.policy.issuer, self.policy.account, self.policy.auditors
        self.op = Operator(self.path, self.policy, self.keys, lambda k: True, lambda: 500, trusted_until=700)
        self.addCleanup(lambda: self.op.db.close())

    def package(self, n=1, expires=600):
        data = f"inert release {n}".encode()
        release = Release(self.policy, n, 400, expires, digest(data))
        return release, data, tuple(k.sign(release.message()) for k in self.secrets)

    @patch("socket.socket", side_effect=AssertionError("network attempt"))
    def test_disconnected(self, sockets):
        self.assertEqual(self.op.apply(self.admin, *self.package()), "bootstrap")
        backup = json.dumps(dict(scope=self.op.scope, records=dict(old="gone", keep="ok"))).encode()
        self.op.restore(self.admin, backup, digest(backup))
        self.op.erase(self.admin, "old")
        self.op.db.close()
        self.op = Operator(self.path, self.policy, self.keys, lambda k: True, lambda: 500, trusted_until=700)
        self.assertEqual(self.op.apply(self.admin, *self.package(2)), "upgrade")
        start = time.monotonic_ns()
        self.op.restore(self.admin, backup, digest(backup))
        elapsed = time.monotonic_ns() - start
        self.assertEqual(self.op.db.execute("SELECT * FROM records").fetchall(), [("keep", "ok")])
        self.assertEqual(len(self.op.audit(self.reader).splitlines()), 5)
        with self.assertRaises(PermissionError):
            self.op.apply(self.admin, *self.package())
        sockets.assert_not_called()
        print(f"synthetic restore_ns={elapsed} socket_attempts={sockets.call_count}")

    def test_reject(self):
        release, data, sigs = self.package()
        for args in [self.package(expires=500), (release, data + b"!", sigs),
                     (release, data, sigs[:1])]:
            with self.assertRaises(PermissionError):
                self.op.apply(self.admin, *args)
        with self.assertRaises(InvalidSignature):
            self.op.apply(self.admin, release, data, (sigs[0], sigs[0]))
        with self.assertRaises(PermissionError):
            self.op.apply(self.reader, *self.package())
        self.op.key_available = lambda k: False
        with self.assertRaises(PermissionError):
            self.op.apply(self.admin, *self.package())
        self.assertEqual(self.op.audit(self.reader), "")

    def test_policy(self):
        for changes in (dict(outbound=True), dict(route="0.0.0.0/0"), dict(auditors="operators")):
            with self.assertRaises(PermissionError):
                replace(self.policy, **changes).validate()

    def test_inventory(self):
        from unittest.mock import Mock
        provider = Mock()
        host = Inventory("tenant", "cell-a", "10.0.1.5", False, False, 2, 1024, 512, 400)
        provider.inspect.return_value = host
        self.assertEqual(plan(self.policy, provider, 2, lambda: 500)["setup_args"][-1], "4")
        provider.inspect.assert_called_once_with("tenant", "cell-a")
        for change in (dict(public_ingress=True), dict(outbound=True), dict(address="10.0.2.1"),
                       dict(available_mib=1023), dict(observed_at=199), dict(account="other")):
            provider.inspect.return_value = replace(host, **change)
            with self.assertRaises(PermissionError):
                plan(self.policy, provider, 2, lambda: 500)

    def test_stale_trust(self):
        self.op.trusted_until = 500
        with self.assertRaises(PermissionError):
            self.op.apply(self.admin, *self.package())
        self.op.trusted_until = 700
        self.op.revoked = {digest(self.keys[0])}
        with self.assertRaises(PermissionError):
            self.op.apply(self.admin, *self.package())
        self.op.revoked = set()
        self.op.apply(self.admin, *self.package())
        self.op.revoked = {self.package()[0].sha256}
        with self.assertRaises(PermissionError):
            self.op.erase(self.admin, "example")
        self.op.revoked = set()
        self.op.key_available = lambda k: False
        with self.assertRaises(PermissionError):
            self.op.restore(self.admin, b"{}", digest(b"{}"))
