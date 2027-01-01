"""Loopback preview exchange for a local control service and a fixed synthetic peer."""
from contextlib import contextmanager, ExitStack
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
import hmac
from pathlib import Path
import re
import secrets
import tempfile
from threading import Thread
import time

from control.service import Service
from control.store import digest, uid
from .policy import Edge, HEADERS, ORIGIN, Workload

LOOPBACK = "127.0.0.1"
MAX_REPLY = 65536


class LocalServer(HTTPServer):
    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(3)
        return sock, addr


@contextmanager
def listen(handler, context):
    with LocalServer((LOOPBACK, 0), handler) as server:
        server.context = context
        server.host = f"{LOOPBACK}:{server.server_port}"
        thread = Thread(target=server.serve_forever, args=(.02,))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


class LocalHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def one(self, name):
        values = self.headers.get_all(name, [])
        return values[0] if len(values) == 1 else ""

    def valid(self):
        return (self.one("Host") == self.server.host
                and self.one("Origin") == "http://" + self.server.host
                and ("Content-Length" not in self.headers or self.one("Content-Length") == "0")
                and not any(k in self.headers for k in ("Cookie", "Transfer-Encoding", "Upgrade"))
                and self.requestline.split()[1] == self.path)

    def reply(self, status=404, body=b"", proof=None):
        self.send_response(status)
        for name, value in HEADERS:
            self.send_header(name, value)
        if proof:
            self.send_header("X-Reply-Proof", proof)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def mac(secret, data):
    return hmac.digest(secret, data, "sha256").hex()


class SyntheticPeer(LocalHandler):
    def do_GET(self):
        secret, produce = self.server.context
        nonce = self.one("X-Nonce")
        if not (self.valid() and re.fullmatch(r"/[0-9a-f]{64}", self.path)
                and re.fullmatch("[0-9a-f]{32}", nonce)):
            return self.reply()
        message = (self.path + nonce).encode()
        if not hmac.compare_digest(self.one("X-Proof").encode(), mac(secret, message).encode()):
            return self.reply()
        data = produce(self.path[1:])
        self.reply(200, data, mac(secret, b"reply" + message + data))


class Viewer(LocalHandler):
    def dispatch(self):
        session = self.one("Authorization")
        if not (self.valid() and re.fullmatch("Bearer [0-9a-f]{64}", session)):
            return self.reply()
        try:
            status, body = self.server.context.exchange(
                self.command, self.path, session[7:], self.one("X-Preview-Grant"))
        except Exception:
            # Fail closed on storage, authentication or audit errors.
            return self.reply()
        self.reply(status, body)

    do_GET = do_POST = do_PUT = do_DELETE = dispatch


class Gateway(Edge):
    """The operator enrolls one credential and sandbox pair over a trusted local channel."""
    def __init__(self, service, database, clock=time.monotonic_ns):
        self.vm = service.mode == "firecracker-dev"
        if self.vm:
            from control.microvm import MicroVM
            if not isinstance(service, MicroVM):
                raise ValueError("Requires a local development cell")
        if (service.mode not in ("simulation", "firecracker-dev") or service.linux
                or service.path.startswith(("postgres:", "postgresql:", "file:"))
                or Path(database).resolve() == Path(service.path).resolve()):
            raise ValueError("Use separate local control and edge databases")
        self.service = service
        self.sessions = {}
        self.observed = {}
        self.peer_secret = secrets.token_bytes(32)
        # Never accept host attestations or admit a real workload in this fixture.
        super().__init__(database, lambda *_: False, self.authorized, clock)

    def observing(self, db, sandbox, now):
        # Observe lifecycle only. The preview peer never connects to the guest.
        from control.microvm import gone, latest, jobs, incidents
        target = db.execute("SELECT task FROM boxes WHERE id=?", (sandbox,)).fetchone()
        if not target or incidents.blocked(db, target["task"]):
            return False
        session = db.execute("""SELECT v.boot, v.scope, v.epoch FROM vm_sessions v
            JOIN credentials c ON v.owner=c.id JOIN boxes b ON b.id=v.box AND b.task=c.task
            WHERE v.box=? AND c.revoked=0 AND c.expires>?""", (sandbox, now)).fetchone()
        sample = latest(db, sandbox)
        if (not session or not sample or not sample["pids"] or self.service.shutdown.is_set()
                or jobs.active(db, sandbox) or gone(session["boot"], session["scope"])):
            return False
        identity = (session["boot"], session["scope"], session["epoch"])
        return identity == self.observed.setdefault(sandbox, identity)

    def lookup(self, sandbox, key_id):
        with self.service.tx() as db:
            now = int(self.service.clock())
            row = db.execute("""SELECT t.org, t.project, t.id, b.revision, c.scopes
                FROM credentials c JOIN tasks t ON t.id=c.task JOIN boxes b ON b.task=t.id
                WHERE c.id=? AND c.expires>? AND c.revoked=0 AND b.id=?
                AND b.state='READY' AND b.expires>? AND b.touched>?""",
                (key_id, now, sandbox, now, now-self.service.idle)).fetchone()
            if (row and {"read", "files"} <= set(row["scopes"].split())
                    and (not self.vm or self.observing(db, sandbox, now))):
                return Workload(row["org"], row["project"], row["id"], sandbox, row["revision"])

    def authorized(self, w, principal, action):
        session = self.sessions.get(principal)
        return (action == "preview" and session is not None and session[0] == w
                and self.lookup(w.sandbox, session[1]) == w)

    def enroll(self, owner, sandbox, key_id):
        if not secrets.compare_digest(owner, self.service.owner):
            raise PermissionError()
        with self.lock:
            w = self.lookup(sandbox, key_id)
            event = "vm-observer-registration" if self.vm else "simulator-registration"
            if not w or (w not in self.active and not self._admit(w, True, event)):
                raise PermissionError()
            viewer = secrets.token_hex(32)
            self.sessions[digest(viewer)] = (w, key_id)
            return w, viewer

    def _drop(self, w):
        super()._drop(w)
        self.sessions = {k:v for k,v in self.sessions.items() if v[0] != w}

    def exchange(self, method, path, viewer, token):
        with self.lock:
            principal = digest(viewer)
            session = self.sessions.get(principal)
        if session:
            w, _ = session
            if path == "/" + w.key():
                if method == "POST":
                    grant = self.issue(w, principal)
                    if grant:
                        return 201, grant.encode()
                elif method == "GET":
                    status, _, data = self.preview(w, principal, token, ORIGIN + path,
                                                   ORIGIN, 8080, read=lambda: self.fetch(path))
                    return status, data
        return 404, b""

    def fetch(self, path):
        # No proxy settings, DNS names, caller-selected ports, redirects, or forwarded headers.
        conn = HTTPConnection(LOOPBACK, self.peer.server_port, timeout=2)
        nonce = uid()
        message = (path + nonce).encode()
        try:
            conn.request("GET", path, headers={"Origin": "http://" + self.peer.host,
                         "X-Nonce": nonce, "X-Proof": mac(self.peer_secret, message)})
            response = conn.getresponse()
            lengths = response.headers.get_all("Content-Length", [])
            if (response.status != 200 or "Transfer-Encoding" in response.headers or
                    len(lengths) != 1 or not lengths[0].isdigit() or not 0 < int(lengths[0]) <= MAX_REPLY):
                return None
            data = response.read(MAX_REPLY+1)
            proof = mac(self.peer_secret, b"reply" + message + data)
            if len(data) == int(lengths[0]) and hmac.compare_digest(response.getheader("X-Reply-Proof",""), proof):
                return data
        except HTTPException:
            return None
        finally:
            conn.close()

    @contextmanager
    def serve(self, produce=lambda key: ("Synthetic preview " + key).encode()):
        with ExitStack() as stack:
            stack.callback(self.db.close)
            self.peer = stack.enter_context(listen(SyntheticPeer, (self.peer_secret, produce)))
            self.viewer = stack.enter_context(listen(Viewer, self))
            stack.callback(self.shutdown)
            yield self


def request(server, method, path, viewer, grant="", **extra):
    conn = HTTPConnection(LOOPBACK, server.server_port, timeout=5)
    try:
        headers = {"Origin":"http://" + server.host, "Authorization":"Bearer " + viewer,
                   "X-Preview-Grant":grant, **extra}
        conn.request(method, path, headers=headers)
        result = conn.getresponse()
        return result.status, result.read(), result.headers
    finally:
        conn.close()


def demo(service):
    key = service.request("POST", "/v1/keys", service.owner, dict(
        task="demo-task", project="demo", scopes=["read","run","files","stop"], ttl_s=300), uid())[1]
    box = service.request("POST", "/v1/sandboxes", key["token"], dict(
        task="demo-task", template="python-v1", budget_u=400, ttl_s=300), uid())[1]["resource"]
    return key, box


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        service = Service(Path(tmp)/"control", uid())
        key, box = demo(service)
        with Gateway(service, Path(tmp)/"edge").serve() as gateway:
            workload, viewer = gateway.enroll(service.owner, box, key["id"])
            args = ("/" + workload.key(), viewer)
            code, grant, _ = request(gateway.viewer, "POST", *args)
            first = request(gateway.viewer, "GET", *args, grant.decode())
            replay = request(gateway.viewer, "GET", *args, grant.decode())
            if code != 201 or first[0] != 200 or replay[0] != 404:
                raise RuntimeError("Preview exchange failed")
            print("Simulator loopback preview passed. Replay denied.")
