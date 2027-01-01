"""Disconnected provider exports and root-approved offline updates."""
from dataclasses import asdict, dataclass
import json
import re

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from enterprise.provider import SignedInventory
from .operator import Inventory, Operator, Release, digest, plan, require


@dataclass(frozen=True)
class Snapshot:
    """A local provider export plus separately observed network and resource facts."""
    instance: dict
    outbound: bool
    cpu: int
    mib: int
    disk_mib: int
    observed: int
    signature: bytes

    def inventory(self):
        raise NotImplementedError

    def host(self, account, cell, address, exposed):
        require(type(address) is str, "private IP required")
        return Inventory(account, cell, address, exposed, self.outbound, self.cpu,
                         self.mib, self.disk_mib, self.observed)


class EC2(Snapshot):
    """One DescribeInstances reservation from an offline test environment."""
    def inventory(self):
        instance, = self.instance["Instances"]
        require(instance["State"]["Name"] == "running", "instance state")
        cell, = (tag["Value"] for tag in instance["Tags"] if tag["Key"] == "Cell")
        exposed = bool(instance.get("PublicIpAddress") or instance.get("PublicDnsName"))
        require(len(instance["NetworkInterfaces"]) == 1, "single interface only")
        nic, = instance["NetworkInterfaces"]
        address, = nic["PrivateIpAddresses"]
        require(address["PrivateIpAddress"] == instance["PrivateIpAddress"]
                and not nic.get("Ipv6Addresses"), "interface mismatch")
        return self.host(self.instance["OwnerId"], cell, instance["PrivateIpAddress"],
                         exposed or bool(nic.get("Association") or address.get("Association")))


class OpenStack(Snapshot):
    """One Nova server export with one fixed IPv4 address."""
    def inventory(self):
        server = self.instance
        require(server["status"] == "ACTIVE", "instance state")
        network, = server["addresses"].values()
        address, = network
        require(address["version"] == 4 and address["OS-EXT-IPS:type"] == "fixed", "fixed IPv4 only")
        return self.host(server["tenant_id"], server["metadata"]["cell"], address["addr"],
                         bool(server.get("accessIPv4") or server.get("accessIPv6")))


@dataclass(frozen=True)
class Authority:
    scope: str
    epoch: int
    issued: int
    expires: int
    workers: int
    inventory_key: str
    delegates: tuple[str, str]
    revoked: tuple[str, ...] = ()

    def body(self):
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":"), allow_nan=False)

    def message(self):
        return b"vander-authority-v1\n" + self.body().encode()

    def update(self, release: Release, rollback_from=None):
        return (b"vander-delegated-v1\n" + digest(self.message()).encode() + b"\n"
                + json.dumps(rollback_from).encode() + b"\n" + release.message())


def verify_roots(operator, grant, signatures):
    require(grant.scope == operator.scope and len(signatures) == 2, "authority scope or quorum")
    for key, signature in zip(operator.keys, signatures):
        key.verify(signature, grant.message())


def current(operator, *, refresh=False):
    row = operator.db.execute("SELECT body,first_sig,second_sig FROM authority").fetchone()
    if not row:
        require(refresh, "no authority")
        return None
    grant = Authority(**json.loads(row[0]))
    verify_roots(operator, grant, row[1:])
    if not refresh:
        require(grant.issued <= operator.clock() < grant.expires, "expired authority")
        require(operator.signers.isdisjoint(grant.revoked), "revoked root")
    return grant


def check_active(operator, seq, artifact):
    grant = current(operator)
    approval = operator.db.execute("SELECT keys FROM approvals WHERE seq=?", (seq,)).fetchone()
    signers = set(json.loads(approval[0])) if approval else operator.signers
    require(signers.isdisjoint(grant.revoked) and signers.isdisjoint(operator.revoked)
            and artifact not in grant.revoked, "withdrawn installation")
    package, = operator.db.execute("SELECT package FROM versions WHERE seq=?", (seq,)).fetchone()
    require(digest(package) == artifact, "damaged installation")


class OfflineOperator(Operator):
    def delegate(self, identity, grant, signatures):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.authorize(identity, self.policy.operators)
            self._trust(digest(grant.message()))
            verify_roots(self, grant, signatures)
            old = current(self, refresh=True)
            require(all(type(n) is int for n in (grant.epoch, grant.issued, grant.expires, grant.workers))
                    and 1 <= grant.workers <= 8
                    and grant.issued <= self.clock() < grant.expires <= grant.issued + 86400
                    and grant.epoch == (old.epoch + 1 if old else 1), "authority version or window")
            require(not old or set(old.revoked).issubset(grant.revoked), "revocation regression")
            keys = (*grant.delegates, grant.inventory_key)
            require(all(re.fullmatch("[0-9a-f]{64}", v) for v in (*keys, *grant.revoked)), "key format")
            fingerprints = {digest(bytes.fromhex(k)) for k in keys}
            require(len(keys) == len(fingerprints) == 3 and fingerprints.isdisjoint(self.signers)
                    and self.signers.isdisjoint(grant.revoked), "separate authorities required")
            self.db.execute("INSERT OR REPLACE INTO authority VALUES(1,?,?,?)",
                            (grant.body(), *signatures))
            self.db.execute("INSERT INTO events VALUES(?,?,?,?)",
                            (int(self.clock()), "delegate", grant.epoch, digest(grant.message())))

    def install(self, identity, snapshot, release, package, signatures, *, rollback_from=None):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._validate(identity, release, package)
            grant = current(self)
            action = self._advance(release)
            delegates = tuple(bytes.fromhex(key) for key in grant.delegates)
            inventory_key = bytes.fromhex(grant.inventory_key)
            withdrawn = set(grant.revoked).union(self.revoked)
            require(release.sha256 not in withdrawn and all(digest(k) not in withdrawn
                    for k in (*delegates, inventory_key)), "withdrawn package or key")
            require(len(signatures) == 2 and grant.issued <= release.issued
                    and release.expires <= grant.expires, "delegation limits")
            for key, signature in zip(delegates, signatures):
                Ed25519PublicKey.from_public_bytes(key).verify(
                    signature, grant.update(release, rollback_from))
            provider = SignedInventory(self.policy, inventory_key, snapshot.inventory(), snapshot.signature)
            deployment = plan(self.policy, provider, grant.workers, self.clock)
            previous = self.db.execute("SELECT max(seq) FROM versions WHERE hash=?",
                                       (release.sha256,)).fetchone()[0]
            if previous is not None or rollback_from is not None:
                require(type(rollback_from) is int and rollback_from == previous, "rollback approval")
                check_active(self, previous, release.sha256)
                action = "rollback"
            self.db.execute("INSERT INTO versions VALUES(?,?,?,?,?)",
                            (release.sequence, self.scope, release.sha256, package, release.expires))
            self.db.execute("INSERT INTO approvals VALUES(?,?,?)",
                            (release.sequence, grant.epoch, json.dumps(list(map(digest, delegates)))))
            self.db.execute("INSERT INTO events VALUES(?,?,?,?)",
                            (int(self.clock()), action, release.sequence, release.sha256))
        return dict(action=action, plan=deployment, sequence=release.sequence)

    def recover(self, identity):
        """Open the last committed installation after SQLite journal recovery."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current(self)
            return self._active(identity)
