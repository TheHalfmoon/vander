"""Only named workloads may run. Never fall back to the host on setup errors."""
from contextlib import contextmanager
import errno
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
TERMINAL = """
import os, sys
if not (os.isatty(0) and os.isatty(1)):
    sys.exit(70)
values = (3, 7, 11)
print("tty ready")
for _ in range(24):
    print("choose sum, count or quit")
    action = sys.stdin.readline(16)
    if action == "size\\n":
        size = os.get_terminal_size(0)
        print(f"size {size.lines}x{size.columns}")
        continue
    if action == "quit\\n":
        print("closed")
        break
    if action not in ("sum\\n", "count\\n"):
        sys.exit(70)
    print(sum(values) if action == "sum\\n" else len(values))
else:
    sys.exit(70)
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
    if command == "pty-demo":
        if argv not in (["pty-demo", "wait"], ["pty-demo", "live"]) and (len(argv)>8 or any(
                choice not in ("sum", "count") for choice in argv[1:])):
            raise ValueError("Unsupported terminal choice")
        return PYTHON + ["-c", TERMINAL]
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


@contextmanager
def _streams(terminal):
    if not terminal:
        yield subprocess.DEVNULL, subprocess.PIPE, None
        return
    import termios
    master, slave = os.openpty()
    try:
        with os.fdopen(slave, "r+b", buffering=0) as stream:
            settings = termios.tcgetattr(slave)
            settings[3] &= ~termios.ECHO
            settings[1] &= ~termios.ONLCR
            termios.tcsetattr(slave, termios.TCSANOW, settings)
            yield stream, stream, master
    finally:
        os.close(master)


def _drain(proc, emit, cancelled, master=None, pump=None):
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout if master is None else master, selectors.EVENT_READ, "stdout")
        selector.register(proc.stderr, selectors.EVENT_READ, "stderr")
        pending = {"stdout": bytearray(), "stderr": bytearray()}
        while selector.get_map():
            if cancelled and cancelled():
                raise RuntimeError("Lease cancelled")
            if pump:
                pump()
            for key, _ in selector.select(.08):
                buf = pending[key.data]
                try:
                    chunk = os.read(key.fd, 16384)
                except OSError as exc:
                    if key.fd != master or exc.errno != errno.EIO:
                        raise
                    chunk = b""  # Linux PTY hangup after the last slave closes.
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


def run(argv, files, timeout_s, emit, cancelled=None, *, reply=None, scratch="/tmp",
        terminal_driver=None, before_launch=None):
    """Emit stdout/stderr lines, then return Linux process metrics. Timeout exits 124."""
    if sys.platform != "linux" or os.geteuid() == 0:
        raise RuntimeError("An unprivileged Linux account is required")
    if type(timeout_s) not in (int, float) or not 0.001 <= timeout_s <= 60 or not callable(emit):
        raise ValueError("Invalid timeout or callback")
    try:
        with tempfile.TemporaryDirectory(dir=scratch, prefix="vander-") as directory:
            args = _prepare(argv, files, directory)
            terminal = argv[0] == "pty-demo"
            live = argv == ["pty-demo", "live"]
            if live != (terminal_driver is not None) or (live and not callable(terminal_driver)):
                raise ValueError("Live terminal requires a dedicated driver")
            waiting = False

            def deliver(event):
                nonlocal waiting
                if not waiting:
                    raise RuntimeError("No terminal prompt")
                if set(event) == {"rows", "cols"} and all(
                        type(n) is int and 1 <= n <= 500 for n in event.values()):
                    import termios
                    termios.tcsetwinsize(master, (event["rows"], event["cols"]))
                    packet = b"size\n"
                elif set(event) == {"input"} and event["input"] in ("sum", "count", "quit"):
                    packet = (event["input"] + "\n").encode("ascii")
                else:
                    raise ValueError("Invalid terminal event")
                if os.write(master, packet) != len(packet):
                    raise RuntimeError("Incomplete terminal reply")
                waiting = False

            def pump():
                if waiting:
                    terminal_driver(deliver)
            if reply is not None and (argv != ["pty-demo"] or not callable(reply)):
                raise ValueError("Interactive replies require pty-demo")
            choices = iter(argv[1:] + ["quit"])
            sent = 0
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
                nonlocal sent, waiting
                if channel == "stderr" and line.startswith("VANDER_USAGE "):
                    result.update(json.loads(line.removeprefix("VANDER_USAGE ")))
                elif channel == "stdout" or line == "second\n" or line.startswith("Expected a JSON array"):
                    emit(channel, line)
                    if terminal and channel=="stdout" and line=="choose sum, count or quit\n":
                        if live:
                            waiting = True
                            return
                        if cancelled and cancelled():
                            raise RuntimeError("Lease cancelled")
                        if argv == ["pty-demo", "wait"]:
                            return
                        choice = reply() if reply is not None else next(choices)
                        if type(choice) is not str or choice not in ("sum", "count", "quit"):
                            raise ValueError("Invalid terminal reply")
                        if sent >= 7 and choice != "quit":
                            raise ValueError("Terminal reply limit")
                        sent += 1
                        packet = (choice+"\n").encode()
                        if os.write(master, packet) != len(packet):
                            raise RuntimeError("Incomplete terminal reply")

            started = time.monotonic_ns()
            if cancelled and cancelled():
                raise RuntimeError('Lease cancelled before launch')
            if before_launch is not None:
                before_launch()
            with _streams(terminal) as (stdin, stdout, master), subprocess.Popen(
                                  cmd, env={"PATH": "/usr/bin"}, stdin=stdin,
                                  stdout=stdout, stderr=subprocess.PIPE,
                                  start_new_session=True) as proc:
                try:
                    if terminal:
                        stdin.close()
                    _drain(proc, forward, cancelled, master, pump if live else None)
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
