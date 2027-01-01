"""Offline EdDSA JWT exchange. The browser never receives issuer signing keys."""
import base64
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
from types import MappingProxyType

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from control import team


def require(ok):
    if not ok:
        raise PermissionError("Identity exchange denied")


def unique(items):
    result = dict(items)
    require(len(items) == len(result))
    return result


def decode(part):
    require(re.fullmatch(rb"[A-Za-z0-9_-]+", part))
    value = base64.urlsafe_b64decode(part + b"=" * (-len(part) % 4))
    require(base64.urlsafe_b64encode(value).rstrip(b"=") == part)
    return value


class Bridge:
    """One enrollment per trusted issuer, audience and control plane."""
    profile = None

    def __init__(self, service, database, issuer, audience, public_key, bindings):
        require(re.fullmatch(r"https://[a-zA-Z0-9.-]+", issuer) and type(audience) is str and audience)
        self.service = service
        self.path = Path(database).resolve()
        require(not service.path.startswith(("postgres://", "postgresql://")))
        control = Path(service.path).resolve()
        require(control.is_file() and self.path != control)
        self.key = Ed25519PublicKey.from_public_bytes(public_key)
        self.issuer, self.audience = issuer, audience
        # Each project member corresponds to one upstream subject.
        self.bindings = MappingProxyType(dict(bindings))
        members = set()
        for (subject, project), member in self.bindings.items():
            require(type(subject) is str and 0 < len(subject) <= 200)
            require(all(re.fullmatch("[a-z0-9-]{1,48}", x) for x in (project, member)))
            require((project, member) not in members)
            members.add((project, member))
        policy = [str(control), issuer, audience, public_key.hex(), sorted(self.bindings.items())]
        if self.profile is not None:
            policy.append(self.profile)
        self.scope = hashlib.sha256(json.dumps(policy).encode()).hexdigest()
        with self.transaction(enroll=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS policy(id INTEGER PRIMARY KEY, scope TEXT)")
            db.execute("INSERT OR IGNORE INTO policy VALUES(1,?)", (self.scope,))
            require(db.execute("SELECT scope FROM policy WHERE id=1").fetchone() == (self.scope,))
            db.execute("CREATE TABLE IF NOT EXISTS challenges(nonce TEXT PRIMARY KEY, subject TEXT, "
                       "project TEXT, task TEXT, issued INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS used(jti TEXT PRIMARY KEY, expires INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS disabled(subject TEXT PRIMARY KEY)")

    @contextmanager
    def transaction(self, enroll=False):
        uri = self.path.as_uri() + ("?mode=rwc" if enroll else "?mode=rw")
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            if not enroll:
                require(db.execute("SELECT scope FROM policy WHERE id=1").fetchone() == (self.scope,))
            yield db

    def challenge(self, subject, project, task):
        require((subject, project) in self.bindings)
        nonce = secrets.token_urlsafe(32)
        now = int(self.service.clock())
        with self.transaction() as db:
            require(not db.execute("SELECT 1 FROM disabled WHERE subject=?", (subject,)).fetchone())
            db.execute("DELETE FROM challenges WHERE issued<=?", (now - 120,))
            db.execute("DELETE FROM used WHERE expires<=?", (now,))
            db.execute("INSERT INTO challenges VALUES(?,?,?,?,?)", (nonce, subject, project, task, now))
        return nonce

    def claims(self, assertion):
        require(type(assertion) is str and 0 < len(assertion) <= 8192)
        try:
            header, body, signature = assertion.encode("ascii").split(b".")
            self.key.verify(decode(signature), header + b"." + body)
            require(json.loads(decode(header).decode(), object_pairs_hook=unique) ==
                    {"alg": "EdDSA", "typ": "vander-login+jwt"})
            data = json.loads(decode(body).decode(), object_pairs_hook=unique)
            require(type(data) is dict and set(data) == {
                "iss", "aud", "sub", "project", "task", "nonce", "jti", "iat", "exp", "amr"})
            require(all(type(data[k]) is str and data[k] for k in data if k not in ("iat", "exp", "amr")))
            require(data["iss"] == self.issuer and data["aud"] == self.audience)
            require(data["amr"] in (["pwd", "otp"], ["pwd", "hwk"]))
            require(type(data["iat"]) is int and type(data["exp"]) is int)
            require(re.fullmatch("[a-zA-Z0-9_-]{16,128}", data["jti"]))
            return data
        except (InvalidSignature, ValueError, RecursionError):
            raise PermissionError("Identity exchange denied") from None

    def exchange(self, assertion, expected_nonce):
        data = self.claims(assertion)
        require(data["nonce"] == expected_nonce)
        subject, project, task = (data[k] for k in ("sub", "project", "task"))
        member = self.bindings.get((subject, project))
        require(member)
        with self.transaction() as db:
            now = int(self.service.clock())
            row = db.execute("SELECT issued FROM challenges WHERE nonce=? AND subject=? AND project=? AND task=?",
                             (expected_nonce, subject, project, task)).fetchone()
            require(row and row[0] <= data["iat"] <= now < data["exp"] <= row[0] + 120)
            require(not db.execute("SELECT 1 FROM disabled WHERE subject=?", (subject,)).fetchone())
            require(db.execute("INSERT OR IGNORE INTO used VALUES(?,?)", (data["jti"], data["exp"])).rowcount)
            db.execute("DELETE FROM challenges WHERE nonce=?", (expected_nonce,))
        # Consume before minting. A crash or denied membership requires a new challenge.
        request = hashlib.sha256(expected_nonce.encode()).hexdigest()
        return team.issue(self.service, project, member, task, request)

    def disable(self, subject):
        """Trusted local administration only. Retry on interruption until every assignment is disabled."""
        assignments = [(p, member) for (sub, p), member in self.bindings.items() if sub == subject]
        require(assignments)
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO disabled VALUES(?)", (subject,))
            db.execute("DELETE FROM challenges WHERE subject=?", (subject,))
        for project, member in assignments:
            team.assign(self.service, project, member, "disabled")
