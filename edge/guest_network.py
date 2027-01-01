"""Operator-side namespace lease for a local Firecracker development sandbox."""
from contextlib import contextmanager
from threading import Event, Thread

from control.store import digest
from .gateway import Gateway
from .netns import ANSWER, QUESTION, REQUEST, PackageNetwork


class GuestNetworks(Gateway):
    def __init__(self, service, database):
        if service.mode != "firecracker-dev":
            raise ValueError("requires a local Firecracker cell")
        super().__init__(service, database)
        self.leased = set()
        self.failed = set()

    def lookup(self, sandbox, key_id):
        with self.service.tx() as db:
            if not db.execute("SELECT 1 FROM vm_sessions WHERE box=? AND owner=?",
                              (sandbox, key_id)).fetchone():
                return None
        return super().lookup(sandbox, key_id)

    def authorized(self, w, principal, action):
        session = self.sessions.get(principal)
        return (action == "package" and session is not None and session[0] == w
                and self.lookup(w.sandbox, session[1]) == w and w not in self.failed)

    @contextmanager
    def attach(self, owner, sandbox, key_id):
        with self.lock:
            if sandbox in self.leased:
                raise PermissionError("already bound")
            self.observed.pop(sandbox, None)
            w, viewer = self.enroll(owner, sandbox, key_id)
            self.leased.add(sandbox)
        try:
            with _Lease(self, w, digest(viewer)) as lease:
                yield lease
        finally:
            with self.lock:
                self.leased.remove(sandbox)
                self.failed.discard(w)
                if w in self.active:
                    self.revoke(w)


class _Lease:
    def __init__(self, edge, workload, principal):
        self.edge, self.workload, self.principal = edge, workload, principal
        self._net = PackageNetwork(edge, workload, principal)
        self._stop = Event()
        self.closed = Event()
        self._watcher = Thread(target=self._watch)

    def _record(self, event, allowed):
        with self.edge.lock, self.edge.db:
            self.edge._audit(self.workload, event, allowed)

    def _live(self):
        with self.edge.lock:
            if (self._stop.is_set() or not self._net.worker.is_alive()
                    or not self.edge._valid(self.workload, self.principal, "package")):
                self._stop.set()
                raise PermissionError("expired network lease")

    def __enter__(self):
        self._net.__enter__()
        try:
            self._live()
            self.namespace = self._net.namespace
            self._record("netns-open-" + str(self.namespace), True)
            self._watcher.start()
        except BaseException:
            self._net.__exit__(None, None, None)
            raise
        return self

    def _watch(self):
        try:
            while not self._stop.wait(.1):
                self._live()
        except PermissionError:
            pass
        except Exception:
            self._record("netns-watch-fault", False)
        finally:
            self._stop.set()
            self._net.__exit__(None, None, None)
            self._record("netns-close-" + str(self.namespace), True)
            self.closed.set()

    def __exit__(self, *exc):
        self._stop.set()
        self._watcher.join()
        if not self.closed.is_set():
            raise RuntimeError("network teardown unconfirmed")

    def configure(self, enabled):
        with self.edge.lock:
            self._live()
            self._change(lambda: self._net.configure(enabled), "policy-enable" if enabled else "policy-disable")

    def rollback(self):
        with self.edge.lock:
            self._live()
            self._change(self._net.rollback, "policy-rollback")

    def _change(self, apply, event):
        try:
            apply()
            self._record(event, True)
        except BaseException:
            self.edge.failed.add(self.workload)
            self._stop.set()
            raise

    def fetch(self):
        """Only the fixed, synthetic mirror can supply bytes to the controller."""
        self._live()
        try:
            answer = self._net.probe(b"Dab" + QUESTION)
            self._record("dns", answer == b"Dab" + ANSWER)
            if answer != b"Dab" + ANSWER:
                raise PermissionError("DNS denied")
            reply = self._net.probe(b"T" + REQUEST)
        except (OSError, RuntimeError) as error:
            raise PermissionError("network unavailable") from error
        self._live()
        if not reply.startswith(b"T") or len(reply) == 1:
            raise PermissionError("package denied")
        return reply[1:]
