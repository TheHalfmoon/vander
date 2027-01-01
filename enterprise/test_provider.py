from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from byoc.operator import Inventory, Policy, Release, Operator, digest
from .provider import SignedInventory, inventory_message


class Host(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.signers = [Ed25519PrivateKey.generate() for _ in range(2)]
        self.host_key = Ed25519PrivateKey.generate()
        self.policy = Policy("tenant", "cell-a", "10.0.1.0/24", "https://login.internal",
                             "operators", "reviewers", "customer-key")
        self.host = Inventory("tenant", "cell-a", "10.0.1.7", False, False, 4, 2048, 1024, 500)
        self.identity = (self.policy.issuer, self.policy.account, self.policy.operators)
        self.operator = Operator(Path(tmp.name)/"releases", self.policy,
                                 tuple(s.public_key().public_bytes_raw() for s in self.signers),
                                 lambda ref: ref == "customer-key", lambda: 500, trusted_until=650)
        self.addCleanup(self.operator.db.close)

    def load(self, host, seq=1, signature=None):
        signature = signature or self.host_key.sign(inventory_message(self.policy, host))
        adapter = SignedInventory(self.policy, self.host_key.public_key().public_bytes_raw(), host, signature)
        payload = f"development fixture {seq}".encode()
        release = Release(self.policy, seq, 490, 620, digest(payload))
        return adapter.rehearse(self.operator, self.identity, 2, release, payload,
                                 tuple(s.sign(release.message()) for s in self.signers))

    @patch("socket.socket", side_effect=AssertionError("network attempt"))
    def test_private_rehearsal(self, network):
        manifest = self.load(self.host)
        self.assertEqual(manifest["action"], "bootstrap")
        self.assertEqual(manifest["plan"]["address"], "10.0.1.7")
        self.assertEqual(self.load(self.host, 2)["action"], "upgrade")
        with self.assertRaises(PermissionError):
            self.load(self.host)
        network.assert_not_called()

    def test_untrusted_or_stale_inventory(self):
        signature = self.host_key.sign(inventory_message(self.policy, self.host))
        with self.assertRaises(InvalidSignature):
            self.load(replace(self.host, available_cpu=8), signature=signature)
        for change in (dict(public_ingress=True), dict(outbound=True), dict(observed_at=199),
                       dict(observed_at=501), dict(address="10.0.2.1"), dict(cell="other"),
                       dict(available_cpu=1), dict(free_disk_mib=10)):
            with self.subTest(change=change), self.assertRaises(PermissionError):
                self.load(replace(self.host, **change))
        self.assertEqual(self.operator.db.execute("SELECT count(*) FROM versions").fetchone(), (0,))
