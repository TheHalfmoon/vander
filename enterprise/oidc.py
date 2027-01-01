"""Disconnected OIDC authorization-code client with an operator-pinned signing root."""
import base64
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import secrets

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from control import team
from .bridge import Bridge, decode, require, unique


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def signed(compact, key_for_header):
    require(type(compact) is str and 0 < len(compact) <= 8192)
    try:
        head, body, signature = compact.encode("ascii").split(b".")
        header = json.loads(decode(head).decode(), object_pairs_hook=unique)
        require(type(header) is dict)
        key_for_header(header).verify(decode(signature), head + b"." + body)
        data = json.loads(decode(body).decode(), object_pairs_hook=unique)
        require(type(data) is dict)
        return data
    except (ValueError, RecursionError, InvalidSignature):
        raise PermissionError("Identity exchange denied") from None


@dataclass(frozen=True)
class Session:
    state: str
    nonce: str
    verifier: str = field(repr=False)


class OIDC(Bridge):
    """Single HTTPS issuer, single audience, Ed25519 and mandatory recent MFA."""
    _hosted = False
    profile = "oidc-code-s256-v1"
    redirect = "https://controller.internal/oidc/callback"

    def __init__(self, service, database, issuer, audience, public_key, bindings):
        super().__init__(service, database, issuer, audience, public_key, bindings)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS oidc_keys(
                       id INTEGER PRIMARY KEY CHECK(id=1), generation INTEGER,
                       kid TEXT, public BLOB, issued INTEGER, expires INTEGER)""")

    def _administration(self, compact, typ, fields):
        def key(header):
            require(header == {"alg": "EdDSA", "typ": typ})
            return self.key
        data = signed(compact, key)
        require(set(data) == {"iss", "aud", "scope", "iat", "exp"} | fields)
        require((data["iss"], data["aud"], data["scope"]) == (self.issuer, self.audience, self.scope))
        now = int(self.service.clock())
        require(type(data["iat"]) is int and type(data["exp"]) is int)
        require(data["iat"] <= now < data["exp"] <= data["iat"] + 86400)
        return data

    def rotate(self, compact):
        """Install one approved public JWK and retire the previous generation."""
        data = self._administration(compact, "vander-jwks+jwt", {"generation", "keys"})
        version = data["generation"]
        require(type(version) is int and 0 < version < 2**63)
        require(type(data["keys"]) is list and len(data["keys"]) == 1)
        jwk = data["keys"][0]
        require(type(jwk) is dict and set(jwk) == {"kid", "kty", "crv", "alg", "use", "x"})
        require((jwk["kty"], jwk["crv"], jwk["alg"], jwk["use"]) == ("OKP", "Ed25519", "EdDSA", "sig"))
        require(type(jwk["kid"]) is str and re.fullmatch("[a-zA-Z0-9_-]{1,80}", jwk["kid"]))
        require(type(jwk["x"]) is str and re.fullmatch("[a-zA-Z0-9_-]{43}", jwk["x"]))
        raw = decode(jwk["x"].encode())
        require(raw != self.key.public_bytes_raw())
        with self.transaction() as db:
            old = db.execute("SELECT generation,kid,public FROM oidc_keys").fetchone()
            require(not old or (version > old[0] and old[1] != jwk["kid"] and old[2] != raw))
            db.execute("""INSERT INTO oidc_keys VALUES(1,?,?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET generation=excluded.generation,kid=excluded.kid,
                       public=excluded.public,issued=excluded.issued,expires=excluded.expires""",
                       (version, jwk["kid"], raw, data["iat"], data["exp"]))
            db.execute("DELETE FROM challenges")

    def begin(self, subject, project, task):
        session = Session(secrets.token_urlsafe(32), self.challenge(subject, project, task),
                          secrets.token_urlsafe(48))
        return session, dict(client_id=self.audience, redirect_uri=self.redirect, response_type="code",
                             scope="openid", state=session.state, nonce=session.nonce, max_age=0,
                             code_challenge_method="S256",
                             code_challenge=b64(hashlib.sha256(session.verifier.encode()).digest()))

    def claims(self, assertion):
        # Legacy assertion-only exchanges must never use the administrative root.
        raise PermissionError("Use the authorization code callback")

    def exchange(self, assertion, expected_nonce):
        raise PermissionError("Use the authorization code callback")

    def complete(self, session, state, code, redeem, *, owner=False):
        """redeem is a trusted, preconfigured token endpoint adapter."""
        require(type(session) is Session and type(state) is str and state.isascii()
                and secrets.compare_digest(state, session.state))
        require(type(code) is str and code.isascii() and 1 <= len(code) <= 1024)
        response = redeem(grant_type="authorization_code", code=code, client_id=self.audience,
                          redirect_uri=self.redirect, code_verifier=session.verifier)
        require(type(response) is dict)
        with self.transaction() as db:
            now = int(self.service.clock())
            key = db.execute("SELECT kid,public,issued,expires FROM oidc_keys").fetchone()
            require(key and key[2] <= now < key[3])

            def verifier(header):
                require(header == {"alg": "EdDSA", "typ": "JWT", "kid": key[0]})
                return Ed25519PublicKey.from_public_bytes(key[1])

            data = signed(response.get("id_token"), verifier)
            require(set(data) == {"iss", "aud", "sub", "nonce", "amr", "auth_time", "iat", "exp"})
            require((data["iss"], data["aud"], data["nonce"]) == (self.issuer, self.audience, session.nonce))
            require(type(data["sub"]) is str)
            require(data["amr"] in (["pwd", "otp"], ["pwd", "hwk"]))
            require(all(type(data[k]) is int for k in ("auth_time", "iat", "exp")))
            row = db.execute("SELECT subject,project,task,issued FROM challenges WHERE nonce=?",
                             (session.nonce,)).fetchone()
            require(row and row[0] == data["sub"])
            subject, project, task, issued = row
            require(issued <= data["auth_time"] <= data["iat"] <= now < data["exp"] <= min(issued+120, key[3]))
            require(not db.execute("SELECT 1 FROM disabled WHERE subject=?", (subject,)).fetchone())
            db.execute("DELETE FROM challenges WHERE nonce=?", (session.nonce,))
            if self._hosted:
                return self._mint(db,subject,project,task,session.nonce,data["exp"],owner)
        if owner:
            from control.owners import session as issue_owner_session
            return issue_owner_session(self.service,project,self.bindings[subject,project],task,
                                       session.nonce,data["exp"])
        return team.issue(self.service, project, self.bindings[subject, project], task,
                          hashlib.sha256(session.nonce.encode()).hexdigest())

    def offboard(self, compact):
        event = self._administration(compact, "vander-disable+jwt", {"sub"})
        require(type(event["sub"]) is str)
        self.disable(event["sub"])

    def disable(self, subject):
        """Commit identity, memberships, credentials, audit and outbox together on local SQLite."""
        targets = [(p, m) for (s, p), m in self.bindings.items() if s == subject]
        require(targets)
        control = Path(self.service.path).resolve()
        with self.transaction() as db:
            db.execute("ATTACH DATABASE ? AS cell", (control.as_uri() + "?mode=rw",))
            for schema in ("main", "cell"):
                require(db.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0] == "delete")
                require(db.execute(f"PRAGMA {schema}.synchronous").fetchone()[0] >= 2)
            db.execute("INSERT OR IGNORE INTO disabled VALUES(?)", (subject,))
            db.execute("DELETE FROM challenges WHERE subject=?", (subject,))
            for project, member in targets:
                changed = db.execute("""UPDATE cell.members SET role='disabled'
                                      WHERE project=? AND member=? AND role<>'disabled'""", (project, member))
                revoked = db.execute("""UPDATE cell.credentials SET revoked=1 WHERE revoked=0 AND id IN
                                      (SELECT credential FROM cell.bindings WHERE project=? AND member=?)""",
                                     (project, member))
                if changed.rowcount or revoked.rowcount:
                    self.service.audit(db, "operator", "assign-disabled", project + "/" + member)
