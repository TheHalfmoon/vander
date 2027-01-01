"""Local consent gate for a single trusted operator-controlled browser context.

Authentication and identity resolution must happen outside this object. Never let
the caller choose the identity from untrusted arguments.
"""
import hashlib
import secrets
import threading
import time
from contextlib import contextmanager


class Session:
    def __init__(self, tenant, owner, *, clock=time.monotonic, archive=None):
        if not tenant or not owner:
            raise ValueError("identity required")
        self.tenant, self.owner = tenant, owner
        self.clock = clock
        self.lock = threading.RLock()
        self.last = clock()
        self.epoch = 0
        self.audit = []
        self.record_disabled = False
        self.record_version = 0
        self.dropped = 0
        self.revoke_ns = None
        self.closed = False
        self.archive = archive
        if archive and archive.identity[:2] != (tenant, owner):
            raise PermissionError("recording identity mismatch")
        self.clip = None
        self._clear(initial=True)

    def _clear(self, *, initial=False):
        self.epoch += 1
        self.grants = {}
        self.consent = frozenset()
        self.viewer = None
        self.handle = None
        self.until = 0
        self.frames = []
        self.recording = False
        self.clip = None
        if self.archive and not initial:
            self.archive.delete(self.tenant, self.owner, "revoke")

    def _now(self):
        now = self.clock()
        if self.closed:
            raise PermissionError("closed")
        if now < self.last:
            self._clear()
            self.closed = True
            raise PermissionError("clock regression")
        self.last = now
        if self.viewer and now >= self.until:
            self.audit.append((now, self.epoch, "expired"))
            self._clear()
        elif self.archive and not self.archive.sweep() and self.clip:
            self.audit.append((now, self.epoch, "retention-expired"))
            self._clear()
        return now

    @contextmanager
    def watch_expiry(self):
        """Sweep independently of HTTP traffic, including stalled client sockets."""
        stop = threading.Event()

        def sweep():
            while not stop.wait(0.1):
                with self.lock:
                    try:
                        self._now()
                    except PermissionError:
                        return  # Closed or clock regression already purged the session.

        worker = threading.Thread(target=sweep, name="session-expiry", daemon=True)
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join()

    def _owner(self, tenant, actor):
        self._now()
        if (tenant, actor) != (self.tenant, self.owner):
            raise PermissionError("owner required")

    def revoke(self, tenant, actor, *, close=False):
        start = time.perf_counter_ns()
        with self.lock:
            self._owner(tenant, actor)
            self.audit.append((self.last, self.epoch, "close" if close else "revoke"))
            self._clear()
            self.closed = close
            self.revoke_ns = time.perf_counter_ns() - start

    def report(self, tenant, actor):
        with self.lock:
            self._owner(tenant, actor)
            return dict(epoch=self.epoch, joined=self.handle is not None,
                        scopes=sorted(self.consent), recording=self.recording,
                        recording_disabled=self.record_disabled, retained=len(self.frames),
                        dropped=self.dropped, revoke_ns=self.revoke_ns,
                        events=self.audit[-20:])

    def invite(self, tenant, actor, viewer, *, scopes=(), seconds=60):
        """Replace all previous grants. View only unless explicitly permitted."""
        with self.lock:
            self._owner(tenant, actor)
            rights = frozenset(scopes)
            if "record" in rights and self.record_disabled:
                raise PermissionError("recording disabled")
            if "persist" in rights and (not self.archive or "record" not in rights):
                raise PermissionError("persistent recording unavailable")
            if not viewer or not rights <= {"input", "capture", "record", "persist"}:
                raise ValueError("invalid viewer or scope")
            if type(seconds) is not int or not 1 <= seconds <= 300:
                raise ValueError("invalid lifetime")
            self._clear()
            if "persist" in rights:
                self.clip = self.archive._consent(seconds)
            self.viewer = viewer
            self.until = self.last + seconds
            self.consent = rights | {"view"}
            token = secrets.token_urlsafe(32)
            self.grants[self._digest(token)] = min(self.until, self.last+30)
            self.audit.append((self.last, self.epoch, "consent", tuple(sorted(self.consent))))
            return token

    @staticmethod
    def _digest(token):
        if not isinstance(token, str) or not 1 <= len(token) <= 128:
            raise PermissionError("invalid grant")
        return hashlib.sha256(token.encode()).digest()

    def exchange(self, tenant, viewer, token):
        with self.lock:
            now = self._now()
            if tenant != self.tenant or not viewer or viewer != self.viewer:
                raise PermissionError("wrong audience")
            if now >= self.grants.pop(self._digest(token), float("-inf")):
                raise PermissionError("invalid or replayed grant")
            handle = secrets.token_urlsafe(32)
            self.handle = self._digest(handle)
            self.audit.append((now, self.epoch, "join"))
            return handle

    def _check(self, tenant, viewer, handle, scope):
        self._now()
        if (tenant != self.tenant or viewer != self.viewer or self.handle is None
                or not secrets.compare_digest(self.handle, self._digest(handle))
                or scope not in self.consent):
            raise PermissionError("inactive or insufficient consent")

    def input(self, tenant, viewer, handle, action):
        """Only short, bounded, trusted input callbacks. No host input bridge."""
        with self.lock:
            self._check(tenant, viewer, handle, "input")
            self.audit.append((self.last, self.epoch, "input"))
            return action()

    def set_recording(self, tenant, viewer, handle, enabled):
        with self.lock:
            self._check(tenant, viewer, handle, "view")
            if type(enabled) is not bool:
                raise ValueError("boolean required")
            if "record" not in self.consent or self.record_disabled:
                if enabled:
                    self.audit.append((self.last, self.epoch, "record-denied"))
                    self.record_disabled = True
                    self._clear()
                raise PermissionError("recording not authorized")
            if self.clip:
                self.archive._change(self.clip, enabled)
            self.record_version += 1
            self.recording = enabled
            self.audit.append((self.last, self.epoch, "record" if enabled else "pause"))

    def frame(self, tenant, viewer, handle, capture_png, *, screenshot=False):
        """Revalidate after capture. A revocation during capture discards the frame."""
        scope = "capture" if screenshot else "view"
        with self.lock:
            self._check(tenant, viewer, handle, scope)
            recording = self.recording
            version = self.record_version
        data = capture_png()
        with self.lock:
            try:
                self._check(tenant, viewer, handle, scope)
            except PermissionError:
                self.dropped += 1
                raise
            if not isinstance(data, bytes) or len(data) > 1048576 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("bounded PNG expected")
            if recording and version != self.record_version:
                self.dropped += 1
            elif self.recording and recording:
                if len(self.frames) == 16:
                    self.dropped += 1
                if self.clip:
                    seq = self.archive._append(self.clip, data)
                    self._check(tenant, viewer, handle, scope)
                    self.frames.append(seq)
                else:
                    self.frames.append(data)
                self.frames = self.frames[-16:]
            if screenshot:
                self.audit.append((self.last, self.epoch, "capture"))
            return data

    def playback(self, tenant, viewer, handle):
        with self.lock:
            self._check(tenant, viewer, handle, "record")
            if self.clip:
                frames = self.archive._read(self.clip)
                self._check(tenant, viewer, handle, "record")
                return frames
            return tuple(self.frames)
