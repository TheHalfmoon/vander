"""Disposable Linux Xvfb release panel. Exposes only the existing loopback consent API."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import select
import subprocess
import time

from .live import Handler, HTTPServer, Session


def command():
    source = Path(__file__).with_suffix(".c").resolve(strict=True)
    network = str(os.stat("/proc/self/ns/net").st_ino)
    return [
        "/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--symlink", "/usr/bin/gawk", "/etc/alternatives/awk",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--chdir", "/tmp",
        "--ro-bind", str(source), "/panel.c",
        "/usr/bin/prlimit", "--core=0", "--cpu=30", "--as=536870912", "--nofile=128",
        "/usr/bin/timeout", "-k", "2", "300", "/bin/sh", "-ec",
        'gcc -std=c11 -Wall -Wextra -Werror -O2 /panel.c -o /tmp/panel -lX11 -lXtst -lpng; '
        'exec xvfb-run -n 44 -s "-screen 0 580x230x24 -nolisten tcp -noreset" /tmp/panel "$1"',
        "panel", network,
    ]


class DesktopFailure(RuntimeError):
    pass


class Desktop:
    def __init__(self, process):
        self.process = process
        self.stats = dict(frames=0, png_bytes=0, edits=0, app_cpu_us=0, app_peak_kib=0)
        self.buffer = bytearray()
        self.deadline = time.monotonic() + 12
        if self.line() != b"READY":
            raise RuntimeError("Desktop failed to start")

    def receive(self):
        remaining = self.deadline - time.monotonic()
        pipe = self.process.stdout
        if remaining <= 0 or not select.select([pipe], [], [], remaining)[0]:
            raise TimeoutError("Desktop timed out")
        chunk = os.read(pipe.fileno(), 65536)
        if not chunk:
            raise EOFError("Desktop closed")
        self.buffer.extend(chunk)

    def line(self):
        while b"\n" not in self.buffer:
            if len(self.buffer) > 96:
                raise DesktopFailure("Invalid desktop response")
            self.receive()
        line, _, self.buffer = self.buffer.partition(b"\n")
        return bytes(line)

    def send(self, command):
        self.deadline = time.monotonic() + 1
        try:
            self.process.stdin.write(command + b"\n")
            self.process.stdin.flush()
            return self.line()
        except (OSError, EOFError) as exc:
            raise DesktopFailure("Desktop worker stopped") from exc

    def screenshot(self):
        meta = re.fullmatch(rb"PNG ([0-9]+) ([0-9]+) ([0-9]+)", self.send(b"FRAME"))
        if not meta or not 1 <= int(meta[1]) <= 1048576:
            raise DesktopFailure("Invalid frame")
        size = int(meta[1])
        try:
            while len(self.buffer) < size:
                self.receive()
        except (OSError, EOFError) as exc:
            raise DesktopFailure("Incomplete frame") from exc
        data = bytes(self.buffer[:size])
        del self.buffer[:size]
        self.stats["frames"] += 1
        self.stats["png_bytes"] += size
        self.stats.update(app_cpu_us=int(meta[2]), app_peak_kib=int(meta[3]))
        return data

    def get_by_label(self, label):
        if label != "Release version":
            raise ValueError("Unknown field")
        return self

    def fill(self, version):
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,20}", version):
            raise ValueError("Invalid version")
        if self.send(b"SET " + version.encode()) != b"OK":
            raise DesktopFailure("Input failed")
        self.stats["edits"] += 1


@contextmanager
def panel():
    # No inherited display, Wayland, agent, proxy, shell startup or credential variables.
    with subprocess.Popen(command(), env={"PATH":"/usr/bin:/bin", "HOME":"/tmp", "LANG":"C"},
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as process:
        try:
            yield Desktop(process)
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)


class DesktopHandler(Handler):
    def do_POST(self):
        if ("Transfer-Encoding" in self.headers or self.headers.get_all("Content-Length", ["0"]) != ["0"]
                or len(self.headers.get_all("Authorization", [])) != 1
                or len(self.headers.get_all("X-Version", [])) > 1):
            return self.reply(400)
        try:
            super().do_POST()
        except DesktopFailure:
            self.server.failed = True
            with self.server.gate.lock:
                if not self.server.gate.closed:
                    self.server.gate.revoke("lab", "owner", close=True)
            self.reply(503)


def serve(owner, ready=print, stop=None, *, archive=None):
    if archive and archive.identity != ("lab", "owner", "guest"):
        raise PermissionError("wrong recording source")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", owner):
        raise ValueError("Provide a fresh VANDER_SESSION_OWNER")
    with panel() as page, HTTPServer(("127.0.0.1", 0), DesktopHandler) as server:
        server.gate = Session("lab", "owner", archive=archive)
        server.owner = owner
        server.page = page
        server.desktop = True
        server.metrics = page.stats
        server.address = "127.0.0.1:" + str(server.server_port)
        server.timeout = .1
        server.failed = False
        try:
            with server.gate.watch_expiry():
                ready("http://" + server.address)
                while not server.failed and (stop is None or not stop.is_set()):
                    if page.process.poll() is not None:
                        raise RuntimeError("Desktop exited or reached its time limit")
                    server.handle_request()
        finally:
            if not server.gate.closed:
                server.gate.revoke("lab", "owner", close=True)


if __name__ == "__main__":
    try:
        serve(os.environ.pop("VANDER_SESSION_OWNER", ""))
    except KeyboardInterrupt:
        pass
