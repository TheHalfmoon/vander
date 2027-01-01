"""Offline rolling fleet controller. Only inert release bytes enter the database."""
from dataclasses import asdict, dataclass
import hashlib
import json
import re

from cryptography.exceptions import InvalidSignature

from .placement import Scheduler


@dataclass(frozen=True)
class Operation:
    fleet: str
    revision: int
    owner: str
    action: str
    digest: str
    host: str
    boot: str
    until_ns: int

    def message(self):
        return b"vander-fleet-v1\n" + json.dumps(asdict(self), sort_keys=True).encode()


def check(condition, reason):
    if not condition:
        raise PermissionError(reason)


class Deployment(Scheduler):
    """Trusted provisioning injects independent owner and per-boot public keys."""
    def __init__(self, file, verify, clock, fleet, owners, hosts):
        super().__init__(file, verify, clock)
        self.fleet, self.owners, self.hosts = fleet, dict(owners), dict(hosts)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS rollout(
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), fleet TEXT,
                stable TEXT, previous TEXT, target TEXT, draining TEXT);
            CREATE TABLE IF NOT EXISTS packages(digest TEXT PRIMARY KEY, data BLOB);
            CREATE TABLE IF NOT EXISTS versions(
                host TEXT PRIMARY KEY, boot TEXT UNIQUE, owner TEXT, digest TEXT);
            CREATE TABLE IF NOT EXISTS fleet_events(
                revision INTEGER PRIMARY KEY, at_ns INTEGER, request BLOB,
                signature BLOB, receipt BLOB);
            CREATE TRIGGER IF NOT EXISTS freeze_membership BEFORE INSERT ON workers
              WHEN EXISTS(SELECT 1 FROM rollout)
              BEGIN SELECT RAISE(ABORT,'fixed fleet'); END;
        """)
        if self.db.execute("SELECT 1 FROM rollout WHERE fleet<>?", (fleet,)).fetchone():
            self.db.close()
            raise PermissionError("wrong fleet")

    def _pool(self):
        pool = super()._pool()
        for name, cell in pool.cells.items():
            if not self.db.execute("SELECT 1 FROM versions WHERE host=?", (name,)).fetchone():
                cell.healthy = False
        return pool

    def apply(self, op, signature, *, package=None, receipt=None):
        check(op.fleet == self.fleet and op.owner in self.owners, "unknown fleet or owner")
        self._verify(self.owners[op.owner], signature, op.message())
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            now = self.inventory.clock()
            seq, = self.db.execute("SELECT coalesce(max(revision),0)+1 FROM fleet_events").fetchone()
            check(type(op.revision) is int and op.revision == seq, "stale revision")
            check(type(op.until_ns) is int and 0 < op.until_ns-now <= 60*10**9, "expired operation")
            check(re.fullmatch("[a-f0-9]{64}", op.digest), "invalid release")
            state = self.db.execute("SELECT stable,previous,target,draining FROM rollout").fetchone()
            if op.action in ("bootstrap", "upgrade"):
                check(type(package) is bytes and 0 < len(package) <= 16*1024*1024
                      and hashlib.sha256(package).hexdigest() == op.digest, "bad package")
                self.db.execute("INSERT OR IGNORE INTO packages VALUES(?,?)", (op.digest, package))
            if op.action in ("drain", "confirm"):
                self._step(op, state, now, receipt)
            else:
                check((op.host, op.boot) == ("", ""), "fleet scope required")
                self._transition(op, state, now)
            self.db.execute("INSERT INTO fleet_events VALUES(?,?,?,?,?)",
                            (seq, now, op.message(), signature, receipt))

    @staticmethod
    def _verify(key, signature, data):
        try:
            key.verify(signature, data)
        except (InvalidSignature, TypeError) as exc:
            raise PermissionError("invalid signature") from exc

    def _transition(self, op, state, now):
        if op.action == "bootstrap":
            check(not state, "already initialized")
            workers = self.db.execute("SELECT name,boot,seen,draining FROM workers").fetchall()
            check(workers and not self.db.execute(
                "SELECT 1 FROM allocations WHERE retired=0").fetchone(), "requires idle inventory")
            for name, boot, seen, draining in workers:
                check((name, boot) in self.hosts and not draining and 0 <= now-seen < 10**10,
                      "untrusted or unavailable host")
                self.db.execute("INSERT INTO versions VALUES(?,?,?,?)",
                                (name, boot, op.owner, op.digest))
            self.db.execute("INSERT INTO rollout VALUES(1,?,?,NULL,NULL,NULL)",
                            (op.fleet, op.digest))
            return
        check(state and not self.db.execute(
            "SELECT 1 FROM versions WHERE owner<>?", (op.owner,)).fetchone(), "wrong owner")
        stable, previous, target, draining = state
        if op.action == "upgrade":
            check(not target and stable != op.digest, "deployment active or unchanged")
        elif op.action == "rollback":
            check(op.digest == (stable if target else previous), "unknown rollback")
        elif op.action == "finish":
            check(target == op.digest and not draining, "unfinished operation")
            check(not self.db.execute("""SELECT 1 FROM versions v JOIN workers w ON v.host=w.name
                WHERE v.digest<>? OR w.boot<>v.boot OR w.draining OR ?-w.seen NOT BETWEEN 0 AND ?
                """, (target, now, 10**10-1)).fetchone(), "inconsistent or unavailable hosts")
            self.db.execute("""UPDATE rollout SET previous=CASE WHEN stable=target
                               THEN previous ELSE stable END,stable=target,target=NULL""")
            return
        else:
            raise ValueError("unknown operation")
        self.db.execute("UPDATE rollout SET target=?", (op.digest,))

    def _step(self, op, state, now, receipt):
        check(state and state[2] == op.digest, "wrong release")
        row = self.db.execute("""SELECT v.digest,w.seen,w.draining FROM versions v
            JOIN workers w ON w.name=v.host AND w.boot=v.boot
            WHERE v.host=? AND v.boot=? AND v.owner=?""", (op.host, op.boot, op.owner)).fetchone()
        check(row and 0 <= now-row[1] < 10**10, "stale host or owner")
        if op.action == "drain":
            check(not state[3] and not row[2] and row[0] != op.digest, "busy or unchanged")
            self.db.execute("UPDATE workers SET draining=1 WHERE name=?", (op.host,))
            self.db.execute("UPDATE rollout SET draining=?", (op.host,))
            return
        check(state[3] == op.host and row[2], "drain required")
        check(not self.db.execute("SELECT 1 FROM allocations WHERE worker=? AND retired=0",
                                  (op.host,)).fetchone(), "live reservations")
        self._verify(self.hosts[op.host, op.boot], receipt, b"installed-and-empty\n"+op.message())
        self.db.execute("UPDATE versions SET digest=? WHERE host=?", (op.digest, op.host))
        self.db.execute("UPDATE workers SET draining=0 WHERE name=?", (op.host,))
        self.db.execute("UPDATE rollout SET draining=NULL")
