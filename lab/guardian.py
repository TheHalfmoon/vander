"""One trusted Linux guardian per private controller pipe, outside the VM scope.

Only this process sees the binding secret on stdin. It never goes into argv,
the cell, a guest snapshot, or the receipt. Same-UID host code remains trusted.
"""
import ctypes
import errno
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import select
import signal
import stat
import subprocess
import sys
import tempfile
import time

CG = Path("/sys/fs/cgroup")
BOOT = Path("/proc/sys/kernel/random/boot_id")


def binding(directory, key, epoch, boot, group):
    if type(key) is not bytes or len(key) != 32 or not re.fullmatch("[0-9a-f]{32}", epoch):
        raise ValueError("invalid guardian identity")
    frame = json.dumps([str(directory), key.hex(), epoch, boot, group]).encode() + b"\n"
    if len(frame) > 4096:
        raise ValueError("binding length")
    return frame


def _directory(path):
    path = Path(path)
    info = path.lstat()
    if (not path.is_absolute() or path.resolve(strict=True) != path
            or not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise PermissionError("private fence directory required")
    return path


def _receipt(key, epoch, boot, group):
    identity = json.dumps(["vander.fenced.v1", os.getuid(), epoch, boot, group]).encode()
    return hmac.new(key, identity, hashlib.sha256).hexdigest().encode() + b"\n"


def verify(directory, key, epoch, boot, group):
    """Require a complete tag for this exact immutable launch identity."""
    try:
        binding(directory, key, epoch, boot, group)
        path = _directory(directory) / (epoch + ".fenced")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            return (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                    and not info.st_mode & 0o077 and info.st_size == 65
                    and hmac.compare_digest(stream.read(66), _receipt(key, epoch, boot, group)))
    except (OSError, ValueError, TypeError):
        return False


def _publish(directory, key, epoch, boot, group):
    directory = _directory(directory)
    # A torn write must never look like a valid receipt. Do not replace an
    # existing receipt, even if a duplicate controller races this one.
    with tempfile.NamedTemporaryFile(dir=directory) as tmp:
        tmp.write(_receipt(key, epoch, boot, group))
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, directory / (epoch + ".fenced"))
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _claim(frame, pid):
    directory, secret, epoch, boot, group = json.loads(frame)
    key = bytes.fromhex(secret)
    uid = os.getuid()
    prefix = f"/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/"
    if (binding(directory, key, epoch, boot, group) != frame
            or boot != BOOT.read_text().strip()
            or not re.fullmatch(re.escape(prefix) + rf"run-p{pid}-i[0-9]+\.scope", group)
            or Path(f"/proc/{pid}/cgroup").read_text().strip()
            not in ("0::" + group, "0::" + group + "/supervisor")):
        raise PermissionError("stale guardian binding")
    directory = _directory(directory)
    # One durable claim per epoch, including failed and interrupted launches.
    with (directory / (epoch + ".claim")).open("xb") as claim:
        claim.write(hashlib.sha256(frame).digest())
        claim.flush()
        os.fsync(claim.fileno())
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return directory, key, epoch, boot, group


def _frames(child, source, cancelled):
    """Watch EOF even during an in-flight guest operation or partial write."""
    watch = select.poll()
    watch.register(source, select.POLLIN)
    deadline = time.monotonic() + 55
    pending = b""
    pidfd = os.pidfd_open(child.pid)
    try:
        watch.register(pidfd, select.POLLIN)
        while time.monotonic() < deadline and not cancelled():
            events = dict(watch.poll(200))
            if pidfd in events or events.get(source, 0) & (select.POLLHUP | select.POLLERR):
                return
            if source in events:
                data = os.read(source, 4096)
                if not data:
                    return
                pending += data
                while b"\n" in pending:
                    frame, pending = pending.split(b"\n", 1)
                    if len(frame) >= 4096:
                        raise ValueError("oversize command")
                    yield frame + b"\n"
                if len(pending) >= 4096:
                    raise ValueError("oversize command")
    finally:
        os.close(pidfd)


def _drain(child, group):
    child.stdin.close()
    for action in (child.terminate, child.kill):
        try:
            child.wait(timeout=1)
            break
        except subprocess.TimeoutExpired:
            action()
    child.wait(timeout=2)
    if group is None:
        return
    scope = CG / group.lstrip("/")
    until = time.monotonic() + 2
    while True:
        try:
            if "populated 0" in (scope / "cgroup.events").read_text().splitlines():
                break
            (scope / "firecracker" / "cgroup.kill").write_text("1\n")
        except OSError as exc:
            # The controller files can disappear between lookup and read or
            # kill. Only absence of the scope itself proves removal here.
            if exc.errno not in (errno.ENOENT, errno.ENODEV, errno.ENXIO, errno.ESRCH):
                raise
            try:
                scope.stat()
            except FileNotFoundError:
                break
        if time.monotonic() >= until:
            raise TimeoutError("scope still occupied")
        time.sleep(.01)
    # Reap adopted VMM descendants after a hard sidecar failure.
    while True:
        try:
            if os.waitpid(-1, os.WNOHANG)[0] == 0:
                if time.monotonic() >= until:
                    raise TimeoutError("unreaped descendants")
                time.sleep(.01)
        except ChildProcessError:
            return


def supervise(arguments):
    if os.getuid() == 0 or os.getuid() != os.geteuid():
        raise PermissionError("ordinary user required")
    # PR_SET_CHILD_SUBREAPER. The guardian only ever creates one process tree.
    if ctypes.CDLL(None).prctl(36, 1, 0, 0, 0):
        raise RuntimeError("child subreaper unavailable")
    descriptors = tuple(map(int, arguments[2:])) if arguments[0] in ("--pre-stage", "--sealed") else ()
    identity = None
    cancelled = False

    def cancel(*_):
        nonlocal cancelled
        cancelled = True

    signal.signal(signal.SIGTERM, cancel)
    signal.signal(signal.SIGINT, cancel)
    signal.signal(signal.SIGHUP, cancel)
    tmp = tempfile.TemporaryDirectory(prefix="vander-cell-", dir="/tmp")
    with tmp:
        child = subprocess.Popen([
            "/usr/bin/systemd-run", "--quiet", "--user", "--scope", "-p", "Delegate=yes",
            "-p", "RuntimeMaxSec=60s", "-p", "TimeoutStopSec=2s",
            "/usr/bin/python3", "-B", "-m", "lab.cell", "--guarded", tmp.name, *arguments],
            pass_fds=descriptors, stdin=subprocess.PIPE, bufsize=0)
        try:
            for fd in descriptors:
                os.close(fd)
            print('{"pid":%d}' % child.pid, flush=True)
            os.set_blocking(child.stdin.fileno(), False)
            if child.stdin.write(b"prepare\n") != 8:
                raise BrokenPipeError("missing cell")
            for frame in _frames(child, 0, lambda: cancelled):
                if identity is None:
                    identity = _claim(frame, child.pid)
                    print('{"bound":true}', flush=True)
                elif child.stdin.write(frame) != len(frame):
                    raise BrokenPipeError("unresponsive cell")
        except (OSError, ValueError, TypeError):
            # A broken controller pipe must still leave termination evidence.
            cancelled = True
        finally:
            _drain(child, identity[-1] if identity else None)
    if identity:
        _publish(*identity)
    return 1 if cancelled else child.returncode


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(supervise(sys.argv[1:]))
