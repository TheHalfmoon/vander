"""Two real IPv4 loopback listeners. No guest, external address or privileged rule."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from control.operator import provision
from control.service import Service
from control.store import uid
from .gateway import Gateway, MAX_REPLY, SyntheticPeer, demo, request
from .policy import HEADERS, LIMIT


class Preview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"edge.db"
        self.now = 0
        self.control = Service(Path(tmp.name)/"sim.db", uid(), clock=lambda: 1800000000)
        self.key, self.box = demo(self.control)
        self.payload = b"permitted synthetic reply"
        self.received = []
        def produce(key):
            self.received.append(key)
            return self.payload
        self.gateway = Gateway(self.control, self.path, lambda: self.now)
        context = self.gateway.serve(produce)
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        self.w, self.viewer = self.gateway.enroll(self.control.owner, self.box, self.key["id"])
        self.url = "/" + self.w.key()

    def grant(self):
        status, data, _ = request(self.gateway.viewer, "POST", self.url, self.viewer)
        self.assertEqual(status, 201)
        self.assertRegex(data.decode(), "^[a-f0-9]{64}$")
        return data.decode()

    def get(self, token, viewer=None, url=None, **headers):
        return request(self.gateway.viewer, "GET", url or self.url, viewer or self.viewer, token, **headers)

    def test_delivery_and_canaries(self):
        token = self.grant()
        seen = []
        original = SyntheticPeer.do_GET
        def capture(handler):
            seen.append(handler.path + str(handler.headers))
            return original(handler)
        with patch.object(SyntheticPeer, "do_GET", capture):
            status, data, headers = self.get(token, **{"X-Personal-Canary": "should-stay-private"})
            self.assertEqual((status, data), (200, self.payload))
            self.assertEqual(self.get(token)[:2], (404, b""))
        self.assertEqual(len(seen), 1)
        self.assertEqual(self.received, [self.w.key()])
        self.assertNotIn("Set-Cookie", headers)
        for name, value in HEADERS:
            self.assertEqual(headers[name], value)
        for secret in (token, self.viewer, self.key["token"], self.control.owner, "should-stay-private"):
            self.assertNotIn(secret, seen[0])
            self.assertNotIn(secret.encode(), self.path.read_bytes())
        self.assertEqual(list(self.gateway.db.execute(
            "SELECT size FROM audit WHERE event='preview-delivery' AND allowed=1")), [(len(data),)])

    def test_denials(self):
        token = self.grant()
        for headers in (dict(Origin="http://127.0.0.1:1"), dict(Host="localhost"), dict(Cookie="private")):
            self.assertEqual(self.get(token, **headers)[0], 404)
        for path in (self.url+"?port=80", "/other", "//"+self.w.key()):
            self.assertEqual(self.get(token, url=path)[0], 404)
        for viewer in (uid()+uid(), self.key["token"], self.control.owner):
            self.assertEqual(self.get(token, viewer=viewer)[0], 404)
        self.assertEqual(request(self.gateway.viewer, "PUT", self.url, self.viewer, token)[0], 404)
        self.assertEqual(request(self.gateway.peer, "GET", self.url, self.viewer, token)[0], 404)
        self.assertEqual(self.received, [])
        self.now += 30 * 10**9
        self.assertEqual(self.get(token)[0], 404)
        self.assertEqual(self.received, [])
        token = self.grant()
        self.gateway.revoke(self.w)
        self.assertEqual(self.get(token)[0], 404)
        self.assertEqual(request(self.gateway.viewer, "POST", self.url, self.viewer)[0], 404)

    def test_tenant_and_viewer_binding(self):
        provision(self.control, "other", "project", "agent", "org", 1000)
        key = self.control.request("POST", "/v1/keys", self.control.owner, dict(
            task="other", project="project", ttl_s=300, scopes=["read","files","run"]), uid())[1]
        other = self.control.request("POST", "/v1/sandboxes", key["token"], dict(
            task="other", template="python-v1", budget_u=200, ttl_s=300), uid())[1]["resource"]
        with self.assertRaises(PermissionError):
            self.gateway.enroll(self.control.owner, self.box, key["id"])
        with self.assertRaises(PermissionError):
            self.gateway.enroll(self.key["token"], self.box, self.key["id"])
        w, viewer = self.gateway.enroll(self.control.owner, other, key["id"])
        self.assertEqual(self.get(self.grant(), viewer=viewer)[0], 404)
        self.assertEqual(self.get(self.grant(), viewer=viewer, url="/"+w.key())[0], 404)
        _, other_viewer = self.gateway.enroll(self.control.owner, self.box, self.key["id"])
        self.assertEqual(self.get(self.grant(), viewer=other_viewer)[0], 404)
        self.assertEqual(self.received, [])

    def test_budget_and_restore(self):
        self.payload = b"a" * (MAX_REPLY+1)
        self.assertEqual(self.get(self.grant())[:2], (404, b""))
        self.payload = b"a" * MAX_REPLY
        db = self.gateway.db
        with db:
            db.execute("INSERT INTO transfers VALUES(?,?)", (self.w.key(True), LIMIT-MAX_REPLY))
        self.assertEqual(self.get(self.grant())[0], 200)
        self.assertEqual(self.get(self.grant())[0], 404)
        self.assertEqual(db.execute("SELECT used FROM transfers").fetchone()[0], LIMIT)
        old = self.grant()
        for revision, action in enumerate(("pause", "resume"), 1):
            self.control.request("POST", "/v1/sandboxes/"+self.box+"/"+action,
                                 self.key["token"], {}, uid(), f'"{revision}"')
        self.assertEqual(self.get(old)[0], 404)
        self.w, self.viewer = self.gateway.enroll(self.control.owner, self.box, self.key["id"])
        self.url = "/" + self.w.key()
        self.assertEqual(self.get(self.grant())[0], 404)

    def test_revoke_while_upstream_waits(self):
        started, release = Event(), Event()
        def blocked(key):
            started.set()
            release.wait(3)
            return self.payload
        self.gateway.peer.context = (self.gateway.peer_secret, blocked)
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.get, self.grant())
            try:
                self.assertTrue(started.wait(2))
                self.control.request("DELETE", "/v1/keys/"+self.key["id"], self.control.owner, key=uid())
            finally:
                release.set()
            self.assertEqual(future.result()[:2], (404, b""))
        self.assertEqual(request(self.gateway.viewer, "POST", self.url, self.viewer)[0], 404)
        self.assertIsNone(self.gateway.db.execute("SELECT used FROM transfers").fetchone())

    def test_audit_and_peer_failure(self):
        token = self.grant()
        self.gateway.db.execute("PRAGMA query_only=ON")
        self.assertEqual(self.get(token)[0], 404)
        self.gateway.db.execute("PRAGMA query_only=OFF")
        self.assertEqual(self.get(token)[0], 404)
        self.gateway.peer.context = (b"rotated", lambda _: self.payload)
        self.assertEqual(self.get(self.grant())[:2], (404, b""))
        self.assertEqual(self.received, [])
