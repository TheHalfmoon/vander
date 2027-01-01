"""Offline edge. This module never opens a network socket or runs a command."""
from dataclasses import asdict, dataclass
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from threading import RLock
import time

REQUIRED = ("jail", "seccomp", "lsm", "private_mounts", "private_network",
            "deny_ipv4", "deny_ipv6", "no_direct_backend", "private_listener",
            "cpu", "memory", "pids", "io", "no_swap", "no_management_secrets")
ORIGIN = "https://preview.vander.invalid"
MIRROR = "https://packages.vander.invalid/pinned"
LIMIT = 100 * 1024 * 1024
HEADERS = (("Cache-Control", "private, no-store"),
           ("Content-Security-Policy", "default-src 'none'; sandbox; frame-ancestors 'none'"),
           ("Content-Type", "text/plain; charset=utf-8"),
           ("X-Content-Type-Options", "nosniff"),
           ("Referrer-Policy", "no-referrer"))


@dataclass(frozen=True)
class Workload:
    organization: str
    project: str
    task: str
    sandbox: str
    epoch: int

    def __post_init__(self):
        if (type(self.epoch) is not int or self.epoch < 1 or
                not all(re.fullmatch("[A-Za-z0-9-]{1,64}", field) for field in (
                    self.organization, self.project, self.task, self.sandbox))):
            raise ValueError("invalid workload")

    def key(self, task_only=False):
        data = asdict(self)
        if task_only:
            del data["sandbox"], data["epoch"]
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def preboot(workload, evidence, verify):
    if type(evidence) is not dict or any(evidence.get(k) is not True for k in REQUIRED):
        return False
    return verify(workload, evidence) is True


def digest(token):
    if type(token) is not str or not re.fullmatch("[a-f0-9]{64}", token):
        return None
    return hashlib.sha256(token.encode()).digest()


class FixtureMirror:
    """In-memory peer. Challenge and credential stay inside the broker boundary."""
    def __init__(self, secret):
        self._secret = secret
        self._challenge = None

    def challenge(self):
        self._challenge = secrets.token_bytes(32)
        return self._challenge

    def read(self, w, credential):
        challenge, self._challenge = self._challenge, None
        if challenge is None:
            raise PermissionError("missing challenge")
        expected = hmac.digest(self._secret, challenge + w.key().encode(), "sha256")
        if not hmac.compare_digest(expected, credential):
            raise PermissionError("mirror authorization")
        return b"synthetic package"


class Edge:
    """One trusted process. Restart discards all active sessions and allowed tasks."""
    def __init__(self, file, verify, member, clock=time.monotonic_ns):
        self.verify, self.member, self.clock = verify, member, clock
        self.lock = RLock()
        self._secret = secrets.token_bytes(32)
        self._mirror = FixtureMirror(self._secret)
        self._issued = {}
        self.db = sqlite3.connect(file, check_same_thread=False)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS transfers(task TEXT PRIMARY KEY, used INTEGER);
            CREATE TABLE IF NOT EXISTS epochs(sandbox TEXT PRIMARY KEY, highest INTEGER);
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, timestamp INTEGER,
                workload TEXT, event TEXT, allowed INTEGER, size INTEGER);
            CREATE TRIGGER IF NOT EXISTS no_updates BEFORE UPDATE ON audit
                BEGIN SELECT RAISE(ABORT,'append only'); END;
            CREATE TRIGGER IF NOT EXISTS no_deletes BEFORE DELETE ON audit
                BEGIN SELECT RAISE(ABORT,'append only'); END;
        """)
        self.active = {}
        self.tokens = {}
        self.halted = False

    def _audit(self, w, event, allow, size=0):
        self.db.execute("INSERT INTO audit VALUES(NULL,?,?,?,?,?)",
                        (time.time_ns(), w.key(), event, int(allow), size))

    def admit(self, w, evidence):
        with self.lock, self.db:
            allowed = not self.halted and preboot(w, evidence, self.verify)
            if allowed:
                allowed = self.db.execute("""INSERT INTO epochs VALUES(?,?)
                    ON CONFLICT(sandbox) DO UPDATE SET highest=excluded.highest
                    WHERE highest<excluded.highest""", (w.sandbox, w.epoch)).rowcount == 1
            if allowed:
                for prior in list(self.active):
                    if prior.sandbox == w.sandbox:
                        self._drop(prior)
            self._audit(w, "preboot", allowed)
            self.db.commit()
            if allowed:
                self.active[w] = self.clock()
            return allowed

    def _drop(self, w):
        self.active.pop(w, None)
        self._issued.pop(w, None)
        self.tokens = {d: item for d, item in self.tokens.items() if item[0] != w}

    def revoke(self, w):
        with self.lock, self.db:
            self._drop(w)
            self._audit(w, "revoke", True)

    def shutdown(self):
        with self.lock, self.db:
            self.halted = True
            self.tokens.clear()
            for w in list(self.active):
                self._drop(w)
                self._audit(w, "shutdown", True)

    def _valid(self, w, principal, action):
        return (not self.halted and w in self.active
                and 0 <= self.clock() - self.active[w] < 3600 * 10**9
                and self.member(w, principal, action) is True)

    def issue(self, w, principal, action="preview"):
        """Trusted authenticated identity adapter supplies the principal, never the URL."""
        with self.lock, self.db:
            now = self.clock()
            self.tokens = {d: item for d, item in self.tokens.items()
                           if 0 <= now-item[3] < 30 * 10**9}
            allow = (action in ("preview", "package") and self._valid(w, principal, action)
                     and len(self.tokens) < 1024)
            if allow:
                times = [t for t in self._issued.get(w, []) if now-t < 60 * 10**9]
                allow = len(times) < 60
                if allow:
                    self._issued[w] = times + [now]
            category = action if type(action) is str and action in ("preview", "package") else "invalid"
            self._audit(w, "issue-" + category, allow)
            if not allow:
                return None
            token = secrets.token_hex(32)
            self.db.commit()
            self.tokens[digest(token)] = (w, principal, action, now)
            return token

    def _consume(self, w, principal, action, token):
        item = self.tokens.pop(digest(token), None)
        return (item is not None and item[:3] == (w, principal, action)
                and 0 <= self.clock()-item[3] < 30 * 10**9 and self._valid(w, principal, action))

    def preview(self, w, principal, token, url, origin, port, method="GET"):
        with self.lock, self.db:
            allowed = (self._consume(w, principal, "preview", token)
                       and url == ORIGIN + "/" + w.key() and origin == ORIGIN
                       and type(port) is int and port == 8080 and method == "GET")
            self._audit(w, "preview", allowed)
            return (200, HEADERS, b"Private fixture") if allowed else (404, HEADERS, b"")

    def package(self, w, principal, token, target, addresses, redirect=False):
        """Only a pinned synthetic package. Broker credentials never enter a guest."""
        with self.lock, self.db:
            allowed = (self._consume(w, principal, "package", token) and target == MIRROR
                       and addresses == ("192.0.2.17",) and redirect is False)
            payload = b""
            if allowed:
                challenge = self._mirror.challenge()
                proof = hmac.digest(self._secret, challenge + w.key().encode(), "sha256")
                try:
                    payload = self._mirror.read(w, proof)
                except PermissionError:
                    allowed = False
            if allowed:
                self.db.execute("INSERT OR IGNORE INTO transfers VALUES(?,0)", (w.key(True),))
                allowed = self.db.execute("""UPDATE transfers SET used=used+?
                   WHERE task=? AND used<=?""", (len(payload), w.key(True), LIMIT-len(payload))).rowcount == 1
            self._audit(w, "package", allowed, len(payload) if allowed else 0)
            return payload if allowed else None
