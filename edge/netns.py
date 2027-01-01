"""Linux-only synthetic package egress using listeners owned by a private netns."""
from collections import Counter
from contextlib import ExitStack
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import threading
import time

from edge.policy import MIRROR

QUESTION = bytes.fromhex("0100 0001 0000 0000 0000") + (
    b"\x08packages\x06vander\x07invalid\x00\x00\x01\x00\x01")
ANSWER = (bytes.fromhex("8500 0001 0001 0000 0000") + QUESTION[10:] +
          bytes.fromhex("c00c 0001 0001 00000000 0004 7f000001"))
REFUSED = bytes.fromhex("8105 0000 0000 0000 0000")
REQUEST = b"GET " + MIRROR.encode() + b"\n"


class PackageNetwork:
    """One trusted controller per admitted workload. Policy starts deny-only."""

    def __init__(self, edge, workload, principal):
        self.edge, self.workload, self.principal = edge, workload, principal
        self.events = Counter()
        self._enabled = False
        self._previous = None
        self._revoked = False
        self._stop = threading.Event()
        self._resources = ExitStack()
        self._probe_lock = threading.Lock()

    def __enter__(self):
        if os.geteuid() == 0 or hasattr(self, "process"):
            raise RuntimeError("requires a fresh instance and ordinary Linux user")
        try:
            self._start()
        except BaseException:
            self._resources.close()
            raise
        return self

    def _start(self):
        channel, peer = socket.socketpair(type=socket.SOCK_SEQPACKET)
        self.channel = self._resources.enter_context(channel)
        channel.settimeout(5)
        with peer:
            self.process = subprocess.Popen([
                "/usr/bin/bwrap", "--die-with-parent", "--new-session", "--unshare-all",
                "--cap-drop", "ALL", "--clearenv", "--ro-bind", "/usr", "/usr",
                "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
                "--proc", "/proc", "--ro-bind", str(Path(__file__).with_name("netns_probe.py")),
                "/probe.py", "--chdir", "/", "/usr/bin/python3", "-IBS", "/probe.py",
            ], stdin=peer, stdout=subprocess.DEVNULL)
        self._resources.callback(self._reap)
        info, fds, flags, _ = socket.recv_fds(channel, 256, 2)
        listeners = [self._resources.enter_context(socket.socket(fileno=fd)) for fd in fds]
        if flags or len(listeners) != 2:
            raise RuntimeError("namespace setup failed")
        self.namespace, interfaces = json.loads(info)
        if self.namespace == os.stat("/proc/self/ns/net").st_ino or interfaces != [[1, "lo"]]:
            raise RuntimeError("expected isolated loopback")
        self.dns, self.proxy = listeners
        self.worker = threading.Thread(target=self._serve)
        self.worker.start()
        self.events["start"] += 1

    def _reap(self):
        self.channel.close()
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()

    def __exit__(self, *exc):
        try:
            self.revoke()
        finally:
            self._stop.set()
            self.worker.join()
            self._resources.close()
            self.events["stop"] += 1

    def configure(self, enabled):
        with self.edge.lock:
            if self._revoked or type(enabled) is not bool or not self.worker.is_alive():
                raise PermissionError("policy unavailable")
            self._previous, self._enabled = self._enabled, enabled
            self.events["configure"] += 1

    def rollback(self):
        with self.edge.lock:
            if self._revoked or self._previous is None:
                raise PermissionError("no policy to restore")
            self._enabled, self._previous = self._previous, None
            self.events["rollback"] += 1

    def revoke(self):
        with self.edge.lock:
            if not self._revoked:
                self._revoked = True
                self._enabled = False
                self.events["revoke"] += 1
                self.edge.revoke(self.workload)

    def _serve(self):
        try:
            while not self._stop.is_set():
                if self.process.poll() is not None:
                    self.events["peer-exit"] += 1
                    self.revoke()
                    return
                ready, _, _ = select.select([self.dns, self.proxy], [], [], .05)
                for listener in ready:
                    if listener is self.dns:
                        query, addr = listener.recvfrom(513)
                        with self.edge.lock:
                            allow = (self._enabled and query[2:] == QUESTION and
                                     self.edge._valid(self.workload, self.principal, "package"))
                            self.events["dns-allow" if allow else "dns-deny"] += 1
                            listener.sendto(query[:2] + (ANSWER if allow else REFUSED), addr)
                    else:
                        with listener.accept()[0] as conn:
                            try:
                                self._deliver(conn)
                            except OSError:
                                self.events["transport-error"] += 1
        except Exception:
            self.events["fault"] += 1
            self.revoke()

    def _deliver(self, conn):
        deadline = time.monotonic() + 1
        request = b""
        while len(request) <= len(REQUEST):
            conn.settimeout(max(0, deadline - time.monotonic()))
            chunk = conn.recv(len(REQUEST) + 1 - len(request))
            if not chunk:
                break
            request += chunk
        with self.edge.lock:
            body = None
            if self._enabled and request == REQUEST:
                token = self.edge.issue(self.workload, self.principal, "package")
                if token:
                    body = self.edge.package(self.workload, self.principal, token,
                                             MIRROR, ("192.0.2.17",))
            self.events["package-allow" if body else "package-deny"] += 1
            with self.edge.db:
                self.edge._audit(self.workload, "mirror-authorized", bool(body), len(body or b""))
            if body:
                try:
                    conn.sendall(body)
                except OSError:
                    with self.edge.db:
                        self.edge._audit(self.workload, "mirror-send-failed", False)
                    raise
                with self.edge.db:
                    self.edge._audit(self.workload, "mirror-sent", True, len(body))

    def probe(self, packet):
        with self._probe_lock:
            self.channel.send(packet)
            result = self.channel.recv(1024)
            if not result:
                raise RuntimeError("probe exited")
            return result
