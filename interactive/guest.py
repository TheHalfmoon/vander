"""Loopback-only human control of a disposable, trusted Firecracker release panel."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
from types import SimpleNamespace

from lab import smoke
from lab.scope import delegated
from runtime.guest import line
from .desktop import Desktop, DesktopFailure, DesktopHandler, HTTPServer, Session
from .guest_image import build


@contextmanager
def panel(scope, root, metrics):
    name = "desktop-" + secrets.token_hex(5)
    with smoke.instance(scope, root, name, secrets.token_hex(16), {}) as vm:
        vm.boot(linked=True)
        deadline = time.monotonic() + 10
        while b"DESKTOP_READY" not in vm.console.read_bytes():
            if vm.process.poll() is not None or time.monotonic() > deadline:
                raise DesktopFailure("guest display failed to start")
            time.sleep(.02)
        with vm.peer.connect("guest.sock") as channel:
            channel.sendall(b"CONNECT 5210\n")
            if not re.fullmatch(rb"OK [1-9][0-9]{0,9}", line(channel, time.monotonic()+1)):
                raise DesktopFailure("vsock refused")
            channel.setblocking(True)
            with channel.makefile("rwb", buffering=0) as stream:
                page = GuestDesktop(SimpleNamespace(stdin=stream, stdout=stream,
                                                    poll=vm.process.poll, vmm=vm.process))
                page.stats = metrics
                yield page


class GuestDesktop(Desktop):
    version = "v1"

    def fill(self, version):
        if self.stats["edits"] >= 32:
            raise PermissionError("edit limit")
        super().fill(version)
        self.version = version

    def screenshot(self):
        if self.stats["frames"] >= 120 or self.stats["png_bytes"] > 7 << 20:
            raise PermissionError("frame limit")
        return super().screenshot()


class GuestHandler(DesktopHandler):
    def do_POST(self):
        if (self.server.remaining <= 0 or time.monotonic() >= self.server.deadline):
            return self.reply(429)
        self.server.remaining -= 1
        super().do_POST()


def serve(assets, owner, ready=print, stop=None, *, archive=None, on_boot=None):
    """Recover one lost worker from acknowledged state. No grant survives a restart."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", owner):
        raise ValueError("Provide a fresh VANDER_SESSION_OWNER")
    if archive and archive.identity != ("lab", "owner", "guest"):
        raise PermissionError("wrong recording source")
    smoke.bounded_unit()
    start = time.monotonic()
    metrics = dict(frames=0, edits=0, png_bytes=0, recoveries=0)
    with delegated() as scope, tempfile.TemporaryDirectory(dir="/tmp") as folder:
        root = Path(folder)
        build(Path(assets), root)
        with HTTPServer(("127.0.0.1", 0), GuestHandler) as server:
            server.owner, server.metrics = owner, metrics
            server.address = "127.0.0.1:" + str(server.server_port)
            server.desktop = True
            server.timeout = .1
            server.remaining = 512
            server.deadline = start + 45
            history = []
            disabled = False
            version = "v1"
            for generation in range(2):
                if time.monotonic() >= server.deadline:
                    break
                run = root / str(generation)
                run.mkdir()
                for name in ("firecracker", "kernel", "initrd"):
                    os.link(root / name, run / name)
                with panel(scope, run, metrics) as page:
                    gate = Session("lab", "owner", archive=archive)
                    gate.record_disabled = disabled
                    if generation:
                        if page.send(b"SET " + version.encode("ascii")) != b"OK":
                            raise DesktopFailure("state restoration failed")
                        page.version = version
                        gate.epoch = history[-1][1] + 1
                        gate.audit.extend(history)
                        gate.audit.append((gate.clock(), gate.epoch, "recovered"))
                        metrics["recoveries"] += 1
                    server.page, server.gate, server.failed = page, gate, False
                    try:
                        with gate.watch_expiry():
                            if on_boot:
                                on_boot(page.process.vmm)
                            if not generation:
                                ready("http://" + server.address)
                            while not server.failed and page.process.poll() is None:
                                if (time.monotonic() >= server.deadline or server.remaining <= 0
                                        or (stop and stop.is_set())):
                                    return metrics
                                usage = smoke.clean(scope)
                                metrics.update(cpu_us=usage["cpu_stat"]["usage_usec"],
                                               peak_bytes=usage["memory_peak_bytes"],
                                               wall_ms=int((time.monotonic()-start)*1000))
                                if metrics["cpu_us"] >= 20_000_000:
                                    return metrics
                                server.handle_request()
                    finally:
                        if not gate.closed:
                            gate.revoke("lab", "owner", close=True)
                        disabled = gate.record_disabled
                        version, history = page.version, gate.audit
                if generation:
                    raise DesktopFailure("recovery exhausted")
    return metrics


if __name__ == "__main__":
    serve(sys.argv[1], os.environ.pop("VANDER_SESSION_OWNER", ""))
