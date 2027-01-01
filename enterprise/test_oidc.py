"""In-process authorization and token endpoints. Synthetic factors and disposable keys."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from control import team
from control.operator import provision
from control.service import Service, Problem
from .bridge import Bridge, require
from .oidc import OIDC, b64


def jwt(key, header, claims):
    raw = ".".join(b64(json.dumps(part).encode()) for part in (header, claims)).encode()
    return raw.decode() + "." + b64(key.sign(raw))


class Provider:
    def __init__(self):
        self.issuer, self.client = "https://login.internal", "lab"
        self.signer, self.kid = Ed25519PrivateKey.generate(), "one"
        self.codes = {}

    def authorize(self, request, **changes):
        require(request["client_id"] == self.client and request["response_type"] == "code")
        require(request["scope"] == "openid" and request["code_challenge_method"] == "S256")
        require(request["redirect_uri"] == OIDC.redirect)
        body = dict(iss=self.issuer, aud=self.client, sub="employee", nonce=request["nonce"],
                    amr=["pwd", "otp"], auth_time=500, iat=500, exp=600)
        body.update(changes)
        code = secrets.token_urlsafe()
        token = jwt(self.signer, dict(alg="EdDSA", typ="JWT", kid=self.kid), body)
        self.codes[code] = request, token
        return code

    def redeem(self, grant_type, client_id, code, code_verifier, redirect_uri):
        require(code in self.codes)
        request, token = self.codes.pop(code)
        require(grant_type == "authorization_code" and client_id == self.client)
        require(redirect_uri == request["redirect_uri"])
        require(b64(hashlib.sha256(code_verifier.encode()).digest()) == request["code_challenge"])
        return {"id_token": token}


@patch("socket.socket", side_effect=AssertionError("network attempt"))
class Identity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        self.now = 500
        self.service = Service(path/"control", secrets.token_hex(32), clock=lambda: self.now)
        self.peer = Service(self.service.path, self.service.owner, bootstrap=False, clock=lambda: self.now)
        provision(self.service, "work", "second", "agent", "tenant", 5000)
        team.assign(self.service, "demo", "alice", "observer")
        team.assign(self.service, "second", "staff", "developer")
        self.root = Ed25519PrivateKey.generate()
        self.provider = Provider()
        self.args = (path/"trust", self.provider.issuer, self.provider.client,
                     self.root.public_key().public_bytes_raw(),
                     {("employee", "demo"): "alice", ("employee", "second"): "staff"})
        self.a, self.b = OIDC(self.service, *self.args), OIDC(self.peer, *self.args)
        self.first = self.bundle(1)
        self.a.rotate(self.first)
        self.start = ("employee", "demo", "demo-task")

    def admin(self, typ, key=None, **data):
        body = dict(iss=self.provider.issuer, aud=self.provider.client, scope=self.a.scope,
                    iat=500, exp=800)
        body.update(data)
        return jwt(key or self.root, dict(alg="EdDSA", typ=typ), body)

    def bundle(self, version, **changes):
        jwk = dict(kid=self.provider.kid, kty="OKP", crv="Ed25519", alg="EdDSA", use="sig",
                   x=b64(self.provider.signer.public_key().public_bytes_raw()))
        return self.admin("vander-jwks+jwt", keys=[jwk], generation=version, **changes)

    def login(self, *args, **claims):
        session, request = self.a.begin(*(args or self.start))
        code = self.provider.authorize(request, **claims)
        return self.b.complete(session, session.state, code, self.provider.redeem)["token"]

    def test_code_state_pkce_nonce(self, network):
        session, request = self.a.begin(*self.start)
        other, _ = self.a.begin(*self.start)
        code = self.provider.authorize(request)
        with self.assertRaises(PermissionError):
            self.b.complete(session, other.state, code, self.provider.redeem)
        self.assertIn(code, self.provider.codes)
        with self.assertRaises(PermissionError):
            self.b.complete(other, other.state, code, self.provider.redeem)
        code = self.provider.authorize(request)
        result = self.b.complete(session, session.state, code, self.provider.redeem)
        self.assertEqual(self.service.request("GET", "/v1/system", result["token"])[1]["project"], "demo")
        with self.assertRaises(PermissionError):
            self.b.complete(session, session.state, code, self.provider.redeem)
        with self.assertRaises(PermissionError):
            self.a.complete(session, session.state, self.provider.authorize(request), self.provider.redeem)
        network.assert_not_called()

    def test_strict_claims(self, network):
        for change in (dict(iss="https://other.internal"), dict(aud=["lab", "other"]),
                       dict(aud="other"), dict(sub="staff"), dict(nonce="wrong"), dict(iat=501),
                       dict(exp=500), dict(exp=621), dict(auth_time=True), dict(auth_time=499),
                       dict(amr=["pwd"]), dict(amr=["otp", "otp"]), dict(role="admin")):
            with self.subTest(change=change), self.assertRaises(PermissionError):
                self.login(**change)
        token = self.login(amr=["pwd", "hwk"])
        with self.assertRaisesRegex(Problem, "SCOPE"):
            self.service.request("POST", "/v1/sandboxes", token, key="denied")
        with self.assertRaisesRegex(Problem, "TASK"):
            self.login("employee", "second", "demo-task")

    def test_rotation_and_restart(self, network):
        old = self.provider.signer
        pending, request = self.b.begin(*self.start)
        self.provider.signer, self.provider.kid = Ed25519PrivateKey.generate(), "two"
        for bad in (self.bundle(2, key=old), self.bundle(2, exp=500), self.bundle(2, scope="other"),
                    self.bundle(2, aud="other"), self.bundle(1)):
            with self.assertRaises(PermissionError):
                self.b.rotate(bad)
        self.a.rotate(self.bundle(2))
        with self.assertRaises(PermissionError):
            self.b.complete(pending, pending.state, self.provider.authorize(request), self.provider.redeem)
        with patch.object(self.provider, "signer", old), self.assertRaises(PermissionError):
            self.login()
        self.login()
        with self.assertRaises(PermissionError):
            OIDC(self.peer, *self.args).rotate(self.first)
        with self.assertRaises(PermissionError):
            Bridge(self.peer, *self.args)
        self.now = 800
        with self.assertRaises(PermissionError):
            self.login(auth_time=800, iat=800, exp=850)

    def test_atomic_disable(self, network):
        keys = [self.login(), self.login("employee", "second", "work")]
        session, request = self.a.begin(*self.start)
        signed = self.admin("vander-disable+jwt", sub="employee")
        with self.assertRaises(PermissionError):
            self.a.offboard(self.admin("vander-disable+jwt", key=self.provider.signer, sub="employee"))
        with patch.object(self.service, "audit", side_effect=RuntimeError("disk")), self.assertRaises(RuntimeError):
            self.a.offboard(signed)
        for key in keys:
            self.peer.request("GET", "/v1/system", key)
        self.b.begin(*self.start)
        self.a.offboard(signed)
        self.b.offboard(signed)
        for key in keys:
            with self.assertRaisesRegex(Problem, "AUTH"):
                self.peer.request("GET", "/v1/system", key)
        with self.assertRaises(PermissionError):
            self.b.complete(session, session.state, self.provider.authorize(request), self.provider.redeem)
        with self.assertRaises(PermissionError):
            OIDC(self.peer, *self.args).begin(*self.start)
        with self.peer.tx() as db:
            self.assertEqual(db.execute("""SELECT count(*) n FROM audit a JOIN outbox o ON a.id=o.event
                                         WHERE action='assign-disabled'""").fetchone()["n"], 2)

    def test_disable_between_consumption_and_issue(self, network):
        original = team.issue
        event = self.admin("vander-disable+jwt", sub="employee")

        def interrupted(*args):
            self.a.offboard(event)
            return original(*args)

        with patch.object(team, "issue", side_effect=interrupted), self.assertRaisesRegex(Problem, "MEMBERSHIP"):
            self.login()
        with self.peer.tx() as db:
            self.assertFalse(db.execute("SELECT 1 FROM credentials").fetchone())

    def test_concurrent_consumption(self, network):
        session, request = self.a.begin(*self.start)
        codes = [self.provider.authorize(request) for _ in range(4)]

        def approve(i):
            try:
                (self.a if i % 2 else self.b).complete(session, session.state, codes[i], self.provider.redeem)
                return 1
            except PermissionError:
                return 0

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(approve, range(4))), 1)

    def test_project_owner(self, _socket):
        from control.owners import enroll
        from control.store import uid
        enroll(self.service,'demo','alice')
        def authenticate(**changes):
            s,r=self.a.begin(*self.start)
            code=self.provider.authorize(r,**changes)
            return self.b.complete(s,s.state,code,self.provider.redeem,owner=True)['token']
        with self.assertRaises(PermissionError):
            authenticate(amr=['pwd'])
        owner=authenticate()
        spec=dict(project='demo',task='demo-task',ttl_s=600,scopes=['read'])
        key=uid()
        def issue(s,token,body=spec,request=key):
            return s.request('POST','/v1/keys',token,body,request)[1]
        with self.assertRaisesRegex(Problem,'OWNER_MFA'):
            issue(self.peer,self.peer.owner)
        with self.assertRaisesRegex(Problem,'NOT_FOUND'):
            issue(self.peer,owner,dict(spec,project='second',task='work'))
        grant=issue(self.service,owner)
        with self.assertRaisesRegex(Problem,'KEY_ALREADY_ISSUED') as replay:
            issue(self.peer,authenticate())
        self.assertEqual(replay.exception.body['key_id'],grant['id'])
        self.assertNotIn('token',replay.exception.body)
        self.assertEqual(self.peer.request('GET','/v1/system',grant['token'])[1]['task'],'demo-task')
        self.peer.request('DELETE','/v1/keys/'+grant['id'],owner,key=uid())
        with self.assertRaisesRegex(Problem,'AUTH'):
            self.service.request('GET','/v1/system',grant['token'])
        next_key=issue(self.service,owner,request=uid())
        self.b.disable('employee')
        with self.assertRaisesRegex(Problem,'MEMBERSHIP'):
            issue(self.service,owner)
        with self.assertRaisesRegex(Problem,'AUTH'):
            self.peer.request('GET','/v1/system',next_key['token'])
        with self.assertRaisesRegex(Problem,'OWNER_MFA'):
            issue(self.service,self.service.owner)
