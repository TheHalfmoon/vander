"""Local pull previews for completed commands and a bounded guest terminal."""
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import time

from control import jobs, owners
from control.store import day, digest
from .gateway import Gateway, MAX_REPLY
from .policy import Workload, digest as grant_id

FRAME = 16
TTL = 30 * 10**9
# Only fixed code goes in argv. No host credential, output, path or viewer input.
_BROKER = """
import hmac, resource, sys
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
key = sys.stdin.buffer.read(32)
challenge = sys.stdin.buffer.read(32)
if len(key) != 32 or len(challenge) != 32 or sys.stdin.buffer.read(1):
    sys.exit(1)
sys.stdout.buffer.write(hmac.digest(key, challenge, 'sha256'))
"""


def _prove(token, challenge):
    if not hasattr(os, "geteuid") or os.geteuid() == 0:
        raise PermissionError("ordinary Linux account required")
    key = bytes.fromhex(token)
    reply = subprocess.run([
        "/usr/bin/bwrap", "--die-with-parent", "--new-session", "--unshare-all",
        "--cap-drop", "ALL", "--clearenv", "--ro-bind", "/usr", "/usr",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--chdir", "/", "/usr/bin/python3", "-IBS", "-c", _BROKER,
    ], input=key + challenge, env={}, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=3, check=True)
    return hmac.compare_digest(reply.stdout, hmac.digest(key, challenge, "sha256"))


@contextmanager
def _output(g, w, principal, key, operation, started):
    """Hold the control write transaction through each audited release."""
    with g.service.tx() as db:
        g.service.lock_task(db, w.task)
        now = int(g.service.clock())
        row = db.execute("""SELECT c.scopes, o.frames FROM credentials c
            JOIN tasks t ON t.id=c.task JOIN boxes b ON b.task=t.id
            JOIN operations o ON o.box=b.id JOIN jobs j ON j.id=o.id AND j.box=b.id
            WHERE c.id=? AND c.expires>? AND c.revoked=0
            AND t.org=? AND t.project=? AND t.id=? AND b.id=? AND b.revision=?
            AND b.state='READY' AND b.expires>? AND b.touched>?
            AND o.id=? AND o.action='commands' AND j.state='succeeded'
            AND length(o.frames) BETWEEN 1 AND ?""",
            (key, now, w.organization, w.project, w.task, w.sandbox, w.epoch,
             now, now-g.service.idle, operation, MAX_REPLY)).fetchone()
        if (not row or not {"read", "run", "files"} <= set(row["scopes"].split())
                or owners.hosted(db) or owners.enrolled(db, w.project)
                or getattr(g.service, "require_identity", False)
                or jobs.active(db, w.sandbox)
                or (g.vm and not g.observing(db, w.sandbox, now))):
            raise PermissionError()
        frames = json.loads(row["frames"])
        if (len(frames) != 2 or frames[0] != dict(seq=1, channel="stdout",
                data=frames[0]["data"], exit_code=None)
                or frames[1] != dict(seq=2, channel="exit", data="", exit_code=0)):
            raise PermissionError()
        data = frames[0]["data"].encode()
        tick = g.clock()
        if (not data or len(data) > MAX_REPLY or g.halted or w not in g.active
                or not 0 <= tick-g.active[w] < 3600 * 10**9
                or not 0 <= tick-started < TTL
                or g.sessions.get(principal) != (w, key)):
            raise PermissionError()
        yield data


class Preview:
    """Context-managed local stream. Give each stream its own enrolled viewer."""

    def __init__(self, gateway, workload, viewer, operation):
        self.g, self.w = gateway, workload
        self._principal, self._operation = digest(viewer), operation
        self._offset = 0
        self._closed = self._owned = self._ready = False

    def _output(self):
        return _output(self.g, self.w, self._principal, self._key, self._operation, self._started)

    def __enter__(self):
        g, w, p = self.g, self.w, self._principal
        token = None
        with g.lock:
            if self._closed or self._owned:
                raise PermissionError()
            session = g.sessions.get(p)
            if not session or session[0] != w:
                with g.db:
                    g._audit(w, "stream-open", False)
                raise PermissionError()
            # Claim this viewer exclusively and invalidate outstanding grants.
            del g.sessions[p]
            g.tokens = {k: v for k, v in g.tokens.items() if v[1] != p}
            self._principal = p = secrets.token_hex(32)
            g.sessions[p] = session
            self._owned = True
            self._key = session[1]
            self._started = g.clock()
        try:
            if not re.fullmatch("[a-f0-9]{32}", self._operation):
                raise PermissionError()
            with g.lock:
                with self._output() as data:
                    self._hash = hashlib.sha256(data).digest()
                token = g.issue(w, p)
            challenge = hashlib.sha256(secrets.token_bytes(32) + w.key().encode()
                                       + self._operation.encode() + self._hash).digest()
            if not token or not _prove(token, challenge):
                raise PermissionError()
            with g.lock, g.db:
                if self._closed or not g._consume(w, p, "preview", token):
                    raise PermissionError()
                with self._output():
                    g._audit(w, "stream-open", True)
                    g.db.commit()
                    self._ready = True
            return self
        except BaseException:
            self._close("stream-open", False)
            raise
        finally:
            with g.lock:
                g.tokens.pop(grant_id(token), None)

    def _close(self, event, allowed=True):
        with self.g.lock:
            if self._closed or not self._owned:
                return
            self._closed = True
            self.g.sessions.pop(self._principal, None)
            self.g.tokens = {k: v for k, v in self.g.tokens.items() if v[1] != self._principal}
            with self.g.db:
                self.g._audit(self.w, event, allowed)

    def cancel(self):
        self._close("stream-cancel")

    def __exit__(self, *exc):
        self._close("stream-disconnect")

    def __iter__(self):
        return self

    def __next__(self):
        g, w = self.g, self.w
        with g.lock:
            if self._closed or not self._ready:
                raise StopIteration
            try:
                with self._output() as data:
                    if hashlib.sha256(data).digest() != self._hash:
                        raise PermissionError()
                    frame = data[self._offset:self._offset+FRAME]
                    with g.db:
                        if not frame or not g._charge(w, len(frame)):
                            raise PermissionError()
                        g._audit(w, "stream-frame", True, len(frame))
                    self._offset += len(frame)
                    if self._offset == len(data):
                        self._close("stream-complete")
                    return frame
            except BaseException:
                self._close("stream-denied", False)
                raise


class TerminalGateway(Gateway):
    """Private broker pinned at first enrollment to one running PTY and VM."""

    def __init__(self, service, database, operation, clock=time.monotonic_ns):
        if not getattr(service, "guest_tty", False) or service.mode != "firecracker-dev":
            raise PermissionError()
        super().__init__(service, database, clock)
        self.operation = operation
        self._binding = None
        self._seen = ()
        self._exit = None

    def select(self, operation):
        """Trusted operator may switch jobs after all viewers disconnect."""
        with self.lock:
            if self.sessions or self.tokens or self.halted:
                raise PermissionError()
            self.operation = operation
            self._binding = None
            self._seen = ()
            self._exit = None

    def exchange(self, *args, **kwargs):
        return 404, b""

    def preview(self, *args, **kwargs):
        raise PermissionError()

    def lookup(self, sandbox, key_id):
        with self.service.tx() as db:
            return self._check(db, sandbox, key_id)

    def _check(self, db, box, key):
        from control.microvm import gone, latest, incidents
        s = self.service
        now = int(s.clock())
        row = db.execute("""SELECT t.org, t.project, t.id, b.revision, c.scopes,
            v.boot, v.scope, v.epoch, v.owner, j.lease, j.state, o.frames
            FROM credentials c JOIN tasks t ON t.id=c.task JOIN boxes b ON b.task=t.id
            JOIN vm_sessions v ON v.box=b.id JOIN credentials a ON a.id=v.owner AND a.task=t.id
            JOIN jobs j ON j.box=b.id AND j.actor=c.id JOIN operations o ON o.id=j.id AND o.box=b.id
            WHERE c.id=? AND c.expires>? AND c.revoked=0 AND a.expires>? AND a.revoked=0
            AND b.id=? AND b.state='READY' AND b.expires>? AND b.touched>? AND b.hold_day=?
            AND j.id=? AND j.deadline>? AND j.lease IS NOT NULL AND o.action='terminal'
            AND j.state IN ('launched','succeeded') AND length(o.frames) BETWEEN 2 AND 4096
            AND NOT EXISTS (SELECT 1 FROM jobs WHERE box=b.id AND id<>j.id AND """
            + jobs.ACTIVE + ")", (key, now, now, box, now, now-s.idle, day(now), self.operation, now)).fetchone()
        if (not row or not {"read", "files", "run"} <= set(row["scopes"].split())
                or s.shutdown.is_set() or owners.hosted(db) or owners.enrolled(db, row["project"])
                or getattr(s, "require_identity", False) or incidents.blocked(db, row["id"])):
            raise PermissionError()
        sample = latest(db, box)
        if not sample or not sample["pids"] or gone(row["boot"], row["scope"]):
            raise PermissionError()
        w = Workload(row["org"], row["project"], row["id"], box, row["revision"])
        identity = (row["boot"], row["scope"], row["epoch"])
        if identity != self.observed.setdefault(box, identity):
            raise PermissionError()
        binding = (w, key, self.operation, row["lease"], row["boot"], row["scope"], row["epoch"], row["owner"])
        if self._binding is None:
            if row["state"] != "launched":
                raise PermissionError()
        elif self._binding != binding:
            raise PermissionError()
        frames = json.loads(row["frames"])
        if not isinstance(frames, list) or len(frames) > 26:
            raise PermissionError()
        code = None
        if row["state"] == "succeeded":
            if not frames:
                raise PermissionError()
            end = frames.pop()
            for channel, number in (("exit", 0), ("timeout", 124)):
                if end == dict(seq=len(frames)+1, channel=channel, data="", exit_code=number):
                    code = number
            if code is None:
                raise PermissionError()
        if len(frames) > 25:
            raise PermissionError()
        output = []
        for seq, frame in enumerate(frames, 1):
            data = frame["data"]
            pattern = "tty ready\n" if seq == 1 else r"(?:21|3|bye|size [0-9]{1,3}x[0-9]{1,3})\n"
            if (frame != dict(seq=seq, channel="stdout", data=data, exit_code=None)
                    or not re.fullmatch(pattern, data) or len(data) > FRAME):
                raise PermissionError()
            output.append(data.encode())
        if (tuple(output[:len(self._seen)]) != self._seen
                or self._exit is not None and (self._exit != code or len(output) != len(self._seen))):
            raise PermissionError()
        self._binding, self._seen, self._exit = binding, tuple(output), code
        return w


class TerminalPreview(Preview):
    """A new viewer is required for every reconnect. Cursor counts stdout records."""

    def __init__(self, gateway, workload, viewer, *, after=0):
        if type(after) is not int or not 0 <= after <= 25:
            principal = digest(viewer)
            with gateway.lock:
                registered = gateway.sessions.get(principal)
                if registered and registered[0] == workload:
                    gateway.sessions.pop(principal)
                    gateway.tokens = {k:v for k,v in gateway.tokens.items() if v[1] != principal}
                    with gateway.db:
                        gateway._audit(workload, "invalid-cursor", False)
            raise ValueError("invalid cursor")
        super().__init__(gateway, workload, viewer, gateway.operation)
        self.cursor = after
        self.exit_code = None

    @contextmanager
    def _output(self):
        g, w = self.g, self.w
        with g.service.tx() as db:
            g.service.lock_task(db, w.task)
            if g._check(db, w.sandbox, self._key) != w:
                raise PermissionError()
            tick = g.clock()
            if (g.halted or w not in g.active or g.operation != self._operation
                    or not 0 <= tick-g.active[w] < 3600 * 10**9
                    or not 0 <= tick-self._started < TTL or self.cursor > len(g._seen)
                    or g.sessions.get(self._principal) != (w, self._key)):
                raise PermissionError()
            yield b"".join(g._seen)

    def __next__(self):
        g, w = self.g, self.w
        while True:
            with g.lock:
                if self._closed or not self._ready:
                    raise StopIteration
                try:
                    with self._output():
                        if self.cursor < len(g._seen):
                            frame = g._seen[self.cursor]
                            with g.db:
                                if not g._charge(w, len(frame)):
                                    raise PermissionError()
                                g._audit(w, "stream-frame", True, len(frame))
                            self.cursor += 1
                            return frame
                        if g._exit is not None:
                            self.exit_code = g._exit
                            self._close("stream-complete")
                except BaseException:
                    self._close("stream-denied", False)
                    raise
                if self._closed:
                    raise StopIteration
            time.sleep(.025)
