from dataclasses import asdict, replace
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from enterprise.provider import inventory_message
from .operator import Policy, Release, digest
from .provider import Authority, EC2, OfflineOperator, OpenStack


def public(key):
    return key.public_key().public_bytes_raw()


def sign(keys, message):
    return tuple(key.sign(message) for key in keys)


class Offline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "cell.db"
        self.roots = [Ed25519PrivateKey.generate() for _ in range(2)]
        self.delegates = [Ed25519PrivateKey.generate() for _ in range(2)]
        self.host = Ed25519PrivateKey.generate()
        self.policy = Policy("123456789012", "cell-a", "10.0.1.0/24", "https://login.internal",
                             "operators", "auditors", "customer-key")
        self.admin = self.policy.issuer, self.policy.account, self.policy.operators
        self.now = 500
        self.open()
        self.addCleanup(lambda: self.op.db.close())
        self.grant = Authority(self.op.scope, 1, 400, 650, 2, public(self.host).hex(),
                               tuple(public(key).hex() for key in self.delegates))
        self.delegate(self.grant)
        address = "10.0.1.5"
        instance = dict(State=dict(Name="running"), Tags=[dict(Key="Cell", Value="cell-a")],
                        PrivateIpAddress=address, NetworkInterfaces=[
                            dict(PrivateIpAddresses=[dict(PrivateIpAddress=address)])])
        self.ec2 = EC2(dict(OwnerId=self.policy.account, Instances=[instance]), False, 2, 1024, 512, 490, b"")
        self.nova = OpenStack(dict(tenant_id=self.policy.account, status="ACTIVE", metadata=dict(cell="cell-a"),
                                   addresses={"private": [{"version": 4, "OS-EXT-IPS:type": "fixed",
                                                           "addr": address}]}), False, 2, 1024, 512, 490, b"")

    def open(self):
        self.op = OfflineOperator(self.path, self.policy, tuple(map(public, self.roots)),
                                  lambda ref: True, lambda: self.now, trusted_until=750)

    def delegate(self, grant):
        self.op.delegate(self.admin, grant, sign(self.roots, grant.message()))

    def snapshot(self, source):
        return replace(source, signature=self.host.sign(inventory_message(self.policy, source.inventory())))

    def install(self, seq=1, package=b"one", rollback=None, snapshot=None):
        release = Release(self.policy, seq, 490, 640, digest(package))
        signatures = sign(self.delegates, self.grant.update(release, rollback))
        return self.op.install(self.admin, snapshot or self.snapshot(self.ec2), release,
                               package, signatures, rollback_from=rollback)

    @patch("socket.socket", side_effect=AssertionError("unexpected socket"))
    def test_interoperability_and_rollback(self, sockets):
        first = self.install()
        second = self.install(2, b"two", snapshot=self.snapshot(self.nova))
        self.assertEqual(first["plan"], second["plan"])
        self.op.erase(self.admin, "gone")
        with self.assertRaises(PermissionError):
            self.install(3)
        self.assertEqual(self.install(3, rollback=1)["action"], "rollback")
        self.assertEqual(self.op.recover(self.admin), 3)
        self.assertEqual(self.op.db.execute("SELECT id FROM deleted").fetchall(), [("gone",)])
        with self.assertRaises(PermissionError):
            self.install(2, b"two", 2)
        sockets.assert_not_called()

    def test_provider_validation(self):
        self.ec2.instance["Instances"][0]["PublicIpAddress"] = "192.0.2.1"
        for source in (self.ec2, replace(self.nova, cpu=1), replace(self.nova, observed=100),
                       replace(self.nova, outbound=True)):
            with self.assertRaises(PermissionError):
                self.install(snapshot=self.snapshot(source))
        with self.assertRaises(InvalidSignature):
            self.install(snapshot=replace(self.snapshot(self.nova), cpu=3))
        self.assertEqual(self.op.db.execute("SELECT count(*) FROM versions").fetchone(), (0,))

    def test_trust_and_rotation(self):
        self.install()
        with self.assertRaises(PermissionError):
            self.delegate(self.grant)
        next_grant = replace(self.grant, epoch=2)
        with self.assertRaises(InvalidSignature):
            self.op.delegate(self.admin, next_grant, sign(self.delegates, next_grant.message()))
        with self.assertRaises(PermissionError):
            self.delegate(replace(next_grant, scope="other"))
        revoked = (digest(public(self.delegates[0])),)
        self.delegates = [Ed25519PrivateKey.generate() for _ in range(2)]
        rotated = replace(next_grant, revoked=revoked, delegates=tuple(public(k).hex() for k in self.delegates))
        self.delegate(rotated)
        self.op.db.close()
        self.open()
        with self.assertRaises(PermissionError):
            self.op.erase(self.admin, "record")
        with self.assertRaises(PermissionError):
            self.delegate(replace(self.grant, epoch=3))
        with self.assertRaises(InvalidSignature):
            self.install(2, b"new")
        self.grant = rotated
        self.install(2, b"new")
        with self.assertRaises(PermissionError):
            self.install(3, rollback=1)
        self.delegate(replace(rotated, epoch=3, revoked=revoked + (digest(b"new"),)))
        with self.assertRaises(PermissionError):
            self.op.recover(self.admin)

    def test_expiry_and_legacy_bypass(self):
        release = Release(self.policy, 1, 490, 640, digest(b"one"))
        with self.assertRaises(PermissionError):
            self.op.apply(self.admin, release, b"one", sign(self.roots, release.message()))
        self.now = 650
        with self.assertRaisesRegex(PermissionError, "expired authority"):
            self.op.recover(self.admin)

    def test_install_failure(self):
        self.install()
        self.op.db.execute("""CREATE TEMP TRIGGER fault BEFORE INSERT ON approvals
                           BEGIN SELECT RAISE(ABORT,'interrupted'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.install(2, b"two")
        self.op.db.close()
        self.open()
        self.assertEqual(self.op.recover(self.admin), 1)
        self.install(2, b"two")
        with self.op.db:
            self.op.db.execute("UPDATE versions SET package=? WHERE seq=2", (b"bad",))
        with self.assertRaisesRegex(PermissionError, "damaged installation"):
            self.op.recover(self.admin)

    def test_process_exit_before_commit(self):
        self.install()
        self.op.db.close()
        release = Release(self.policy, 2, 490, 640, digest(b"two"))
        data = dict(path=str(self.path), policy=asdict(self.policy),
                    roots=[public(key).hex() for key in self.roots],
                    signatures=[sig.hex() for sig in sign(self.delegates, self.grant.update(release))],
                    instance=self.ec2.instance, inventory=self.snapshot(self.ec2).signature.hex())
        child = """
import json, os, sys
from byoc.operator import Policy, Release, digest
from byoc.provider import EC2, OfflineOperator
d = json.load(sys.stdin)
policy = Policy(**d['policy'])
op = OfflineOperator(d['path'], policy, tuple(map(bytes.fromhex, d['roots'])),
                     lambda ref: True, lambda: 500, trusted_until=750)
op.db.create_function('interrupt_install', 0, lambda: os._exit(71))
op.db.execute('CREATE TEMP TRIGGER fault BEFORE INSERT ON events BEGIN SELECT interrupt_install(); END')
snapshot = EC2(d['instance'], False, 2, 1024, 512, 490, bytes.fromhex(d['inventory']))
op.install((policy.issuer, policy.account, policy.operators), snapshot,
           Release(policy, 2, 490, 640, digest(b'two')), b'two', tuple(map(bytes.fromhex, d['signatures'])))
"""
        result = subprocess.run([sys.executable, "-B", "-c", child], input=json.dumps(data),
                                text=True, timeout=30, cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(result.returncode, 71)
        self.open()
        self.assertEqual(self.op.recover(self.admin), 1)
        self.assertEqual(self.op.db.execute("SELECT seq FROM approvals").fetchall(), [(1,)])
        self.install(2, b"two")
