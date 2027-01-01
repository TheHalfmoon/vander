"""Disconnected BYOC rehearsal. Store inert releases only. No provider SDK."""
from dataclasses import asdict, dataclass
import hashlib
import ipaddress
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Protocol

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def require(condition, reason):
    if not condition:
        raise PermissionError(reason)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Policy:
    account: str
    cell: str
    route: str
    issuer: str
    operators: str
    auditors: str
    key_ref: str
    outbound: bool = False

    def validate(self):
        for value in (self.account, self.cell, self.operators, self.auditors, self.key_ref):
            require(re.fullmatch(r"[a-z0-9-]{3,64}", value), "invalid scope")
        require(self.operators != self.auditors and self.outbound is False, "boundary")
        require(re.fullmatch(r"https://[a-z0-9.-]+\.internal", self.issuer), "private issuer")
        network = ipaddress.IPv4Network(self.route)
        require(any(network.subnet_of(ipaddress.IPv4Network(block)) for block in
                    ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")), "public route")


@dataclass(frozen=True)
class Inventory:
    account: str
    cell: str
    address: str
    public_ingress: bool
    outbound: bool
    available_cpu: int
    available_mib: int
    free_disk_mib: int
    observed_at: int


class Provider(Protocol):
    def inspect(self, account: str, cell: str) -> Inventory: ...


def plan(policy: Policy, provider: Provider, workers: int, clock=time.time):
    """Read-only sizing gate for a loopback development cell on a customer host."""
    policy.validate()
    require(type(workers) is int and 1 <= workers <= 8, "worker count")
    host = provider.inspect(policy.account, policy.cell)
    require((host.account, host.cell) == (policy.account, policy.cell), "wrong host")
    require(type(host.observed_at) is int and 0 <= clock() - host.observed_at <= 300, "stale inventory")
    network = ipaddress.IPv4Network(policy.route)
    address = ipaddress.IPv4Address(host.address)
    require(address in network and address not in (network.network_address, network.broadcast_address)
            and host.public_ingress is False and host.outbound is False, "network boundary")
    for available, floor in ((host.available_cpu, workers), (host.available_mib, 512 + 256 * workers),
                             (host.free_disk_mib, 512)):
        require(type(available) is int and available >= floor, "insufficient capacity")
    return dict(account=policy.account, cell=policy.cell, address=str(address),
                setup_args=["--mode", "linux-dev", "--workers", str(workers), "--slots", str(2 * workers)])


@dataclass(frozen=True)
class Release:
    policy: Policy
    sequence: int
    issued: int
    expires: int
    sha256: str

    def message(self) -> bytes:
        return b"vander-offline-v1\n" + json.dumps(
            asdict(self), sort_keys=True, separators=(",", ":")).encode()


class Operator:
    """Trusted caller supplies verified identity claims and current offline trust roots."""
    def __init__(self, path: Path, policy: Policy, keys: tuple[bytes, bytes],
                 key_available, clock=time.time, *, trusted_until=0, revoked=()):
        policy.validate()
        require(len(keys) == len(set(keys)) == 2, "dual control")
        self.trusted_until = trusted_until
        self.revoked = frozenset(revoked)
        self.signers = frozenset(map(digest, keys))
        self.keys = tuple(Ed25519PublicKey.from_public_bytes(k) for k in keys)
        self.policy, self.clock, self.key_available = policy, clock, key_available
        self.db = sqlite3.connect(path, isolation_level="IMMEDIATE")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS authority(id INTEGER PRIMARY KEY CHECK(id=1),
          body TEXT, first_sig BLOB, second_sig BLOB);
        CREATE TABLE IF NOT EXISTS approvals(seq INTEGER PRIMARY KEY, epoch INTEGER, keys TEXT);
        CREATE TABLE IF NOT EXISTS versions(seq INTEGER PRIMARY KEY, scope TEXT, hash TEXT,
          package BLOB, expires INTEGER);
        CREATE TABLE IF NOT EXISTS deleted(id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS events(at INTEGER, operation TEXT, seq INTEGER, hash TEXT);
        """)
        self.scope = digest(json.dumps(asdict(policy), sort_keys=True).encode())
        if self.db.execute("SELECT 1 FROM versions WHERE scope<>?", (self.scope,)).fetchone():
            self.db.close()
            raise PermissionError("wrong account or cell")

    def _trust(self, artifact):
        require(type(self.trusted_until) is int and self.clock() < self.trusted_until,
                "expired trust inventory")
        require(artifact not in self.revoked and self.signers.isdisjoint(self.revoked),
                "withdrawn release or signer")

    def authorize(self, identity: tuple[str, str, str], role: str):
        require(identity == (self.policy.issuer, self.policy.account, role), "role denied")

    def preflight(self, identity, release: Release, package: bytes, signatures: tuple[bytes, bytes]):
        require(not self.db.execute("SELECT 1 FROM authority").fetchone(), "delegated updates only")
        self._validate(identity, release, package)
        require(len(signatures) == 2, "two signatures required")
        for key, signature in zip(self.keys, signatures):
            key.verify(signature, release.message())
        return self._advance(release)

    def _validate(self, identity, release, package):
        self.authorize(identity, self.policy.operators)
        self._trust(release.sha256)
        require(release.policy == self.policy, "policy mismatch")
        require(self.key_available(self.policy.key_ref) is True, "key missing")
        require(type(package) is bytes and 0 < len(package) <= 16 << 20
                and digest(package) == release.sha256, "artifact mismatch")
        require(all(type(n) is int for n in (release.sequence, release.issued, release.expires))
                and release.sequence >= 1
                and release.issued <= self.clock() < release.expires <= release.issued + 86400,
                "invalid release window")

    def _advance(self, release):
        last = self.db.execute("SELECT seq, scope FROM versions ORDER BY seq DESC LIMIT 1").fetchone()
        require(not last or (last[1] == self.scope and release.sequence > last[0]), "rollback or drift")
        return "upgrade" if last else "bootstrap"

    def apply(self, identity, release, package, signatures):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            op = self.preflight(identity, release, package, signatures)
            self.db.execute("INSERT INTO versions VALUES(?,?,?,?,?)",
                            (release.sequence, self.scope, release.sha256, package, release.expires))
            self.db.execute("INSERT INTO events VALUES(?,?,?,?)",
                            (int(self.clock()), op, release.sequence, release.sha256))
        return op

    def _active(self, identity):
        self.authorize(identity, self.policy.operators)
        row = self.db.execute("SELECT seq,scope,expires,hash FROM versions ORDER BY seq DESC LIMIT 1").fetchone()
        require(row and row[1] == self.scope and row[2] > self.clock()
                and self.key_available(self.policy.key_ref) is True, "inactive")
        self._trust(row[3])
        if self.db.execute("SELECT 1 FROM authority").fetchone():
            from .provider import check_active
            check_active(self, row[0], row[3])
        return row[0]

    def erase(self, identity, record: str):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            seq = self._active(identity)
            self.db.execute("INSERT OR IGNORE INTO deleted VALUES(?)", (record,))
            self.db.execute("DELETE FROM records WHERE id=?", (record,))
            self.db.execute("INSERT INTO events VALUES(?,?,?,?)",
                            (int(self.clock()), "erase", seq, None))

    def restore(self, identity, backup: bytes, trusted_hash: str):
        """Merge a trusted, scope-bound synthetic backup. Keep deletion history local."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            seq = self._active(identity)
            require(len(backup) <= 1 << 20 and digest(backup) == trusted_hash, "backup integrity")
            data = json.loads(backup)
            require(data["scope"] == self.scope and type(data["records"]) is dict, "backup scope")
            for name, value in data["records"].items():
                require(type(value) is str, "invalid backup")
                self.db.execute("""INSERT OR IGNORE INTO records
                  SELECT ?,? WHERE NOT EXISTS(SELECT 1 FROM deleted WHERE id=?)""", (name, value, name))
            self.db.execute("INSERT INTO events VALUES(?,?,?,?)",
                            (int(self.clock()), "restore", seq, trusted_hash))

    def audit(self, identity) -> str:
        self.authorize(identity, self.policy.auditors)
        return "".join(json.dumps(dict(at=at, operation=op, sequence=n, sha256=h)) + "\n"
                       for at, op, n, h in self.db.execute("SELECT * FROM events ORDER BY rowid"))
