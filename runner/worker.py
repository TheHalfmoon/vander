"""Only named workloads may run. Never fall back to the host on setup errors."""
import json
import os
import re
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


PYTHON = ["/usr/bin/python3", "-I", "-S", "-B", "-u"]
SUMMARY = """
import json,sys
try:
    with open(sys.argv[1], encoding="utf-8") as source:
        values = json.load(source)
    if type(values) is not list or not all(type(n) is int and -(2**63) <= n < 2**63 for n in values):
        raise ValueError()
except (ValueError, RecursionError):
    print("Expected a JSON array of signed 64-bit integers", file=sys.stderr)
    sys.exit(65)
print(json.dumps(dict(count=len(values), sum=sum(values), min=min(values, default=None),
                      max=max(values, default=None)), separators=(",", ":")))
"""
STREAM = """
import sys,time
print("first")
time.sleep(.1)
print("second", file=sys.stderr)
time.sleep(.1)
print("last")
"""


def _prepare(argv, files, directory):
    if (type(argv) is not list or not 1 <= len(argv) <= 64 or type(files) is not dict
            or any(type(x) is not str or "\0" in x for x in argv)
            or sum(len(x.encode()) for x in argv) > 32768):
        raise ValueError("Invalid arguments")
    command = argv[0]
    if command == "echo":
        return ["/usr/bin/printf", "%s\\n", " ".join(argv[1:])]
    if argv == ["pwd"]:
        return ["/usr/bin/pwd"]
    if argv == ["stream-demo"]:
        return PYTHON + ["-c", STREAM]
    if argv == ["wait"]:
        return ["/usr/bin/sleep", "10"]
    if len(argv) != 2 or command not in ("python", "python3", "cat", "wc", "sha256sum", "json-summary"):
        raise ValueError("Unsupported command")

    name = argv[1]
    content = files.get(name)
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", name) or type(content) is not str:
        raise ValueError("Expected one uploaded file")
    data = content.encode()
    if len(data) > 1048576:
        raise ValueError("Input exceeds one MiB")
    if command in ("python", "python3"):
        if name != "hello.py" or content.removesuffix("\n") not in ("print('ok')", 'print("ok")'):
            raise ValueError("Only the exact quickstart is supported")
        args = PYTHON + [name]
    elif command == "json-summary":
        args = PYTHON + ["-c", SUMMARY, name]
    else:
        args = ["/usr/bin/" + command, "--", name]
    (Path(directory) / name).write_bytes(data)
    return args


# The outer bubblewrap process does not reliably reap the workload across
# PID namespaces. Measure the direct child inside the namespace instead.
MONITOR = """
import json,os,signal,sys
timed_out = False
def expire(*_):
    global timed_out
    timed_out = True
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
signal.signal(signal.SIGALRM, expire)
pid = os.posix_spawn(sys.argv[2], sys.argv[2:], os.environ)
signal.setitimer(signal.ITIMER_REAL, float(sys.argv[1]))
_, status, usage = os.wait4(pid, 0)
signal.setitimer(signal.ITIMER_REAL, 0)
code = 124 if timed_out else os.waitstatus_to_exitcode(status)
print("VANDER_USAGE", json.dumps(dict(exit_code=code, peak_kib=usage.ru_maxrss,
      cpu_us=round((usage.ru_utime+usage.ru_stime)*1000000))), file=sys.stderr)
"""


def _drain(proc, emit, cancelled):
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ, "stdout")
        selector.register(proc.stderr, selectors.EVENT_READ, "stderr")
        pending = {"stdout": bytearray(), "stderr": bytearray()}
        while selector.get_map():
            if cancelled and cancelled():
                raise RuntimeError("Lease cancelled")
            for key, _ in selector.select(.08):
                buf = pending[key.data]
                chunk = os.read(key.fd, 16384)
                if not chunk:
                    selector.unregister(key.fileobj)
                    if buf:
                        emit(key.data, buf.decode("utf-8", "replace"))
                    continue
                buf.extend(chunk)
                lines = buf.split(b"\n")
                pending[key.data] = lines.pop()
                for line in lines:
                    emit(key.data, line.decode("utf-8", "replace") + "\n")


def run(argv, files, timeout_s, emit, cancelled=None):
    """Emit stdout/stderr lines, then return Linux process metrics. Timeout exits 124."""
    if sys.platform != "linux" or os.geteuid() == 0:
        raise RuntimeError("An unprivileged Linux account is required")
    if type(timeout_s) not in (int, float) or not 0.001 <= timeout_s <= 60 or not callable(emit):
        raise ValueError("Invalid timeout or callback")
    try:
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="vander-") as directory:
            args = _prepare(argv, files, directory)
            # GNU timeout runs independently of the service and the event consumer.
            cmd = ["/usr/bin/timeout", "--kill-after=0.1s", f"{timeout_s + .25:.6f}s",
                   "/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session",
                   "--cap-drop", "ALL", "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
                   "--symlink", "usr/lib64", "/lib64", "--ro-bind", directory, "/workspace",
                   "--chdir", "/workspace", "--clearenv", "--setenv", "LANG", "C.UTF-8",
                   "--", *PYTHON, "-c", MONITOR, str(timeout_s), *args]
            # Workloads have fixed stderr. Uploaded bytes can only reach stdout.
            result = {}

            def forward(channel, line):
                if channel == "stderr" and line.startswith("VANDER_USAGE "):
                    result.update(json.loads(line.removeprefix("VANDER_USAGE ")))
                elif channel == "stdout" or line == "second\n" or line.startswith("Expected a JSON array"):
                    emit(channel, line)

            started = time.monotonic_ns()
            if cancelled and cancelled():
                raise RuntimeError('Lease cancelled before launch')
            with subprocess.Popen(cmd, env={"PATH": "/usr/bin"}, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  start_new_session=True) as proc:
                try:
                    _drain(proc, forward, cancelled)
                except BaseException:
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    raise
            if proc.returncode or result.get("exit_code") not in (0, 65, 124):
                raise RuntimeError("Linux workload or monitor failed")
            result["wall_us"] = (time.monotonic_ns() - started) // 1000
            return result
    except OSError as exc:
        raise RuntimeError("Linux runner unavailable") from exc
