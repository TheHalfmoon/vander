"""Linux user-scope crash drill. No VM, privilege changes or persistent unit."""
import json
import os
from pathlib import Path
import secrets
import select
import subprocess
import sys
import time


def supervisor():
    child = subprocess.Popen(["/usr/bin/sleep", "30"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(child.pid, flush=True)
    os._exit(0)  # Abrupt exit, no wait, signals or Python cleanup.


def drill():
    unit = "vander-deadline-" + secrets.token_hex(10) + ".scope"
    ctl = ["systemctl", "--user"]
    command = ["systemd-run", "--user", "--scope", "--unit=" + unit,
               "-p", "Delegate=yes", "-p", "RuntimeMaxSec=3s", "-p", "TimeoutStopSec=2s",
               sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--supervisor"]
    start = time.monotonic()
    fd = None
    try:
        result = subprocess.run(command, text=True, capture_output=True, timeout=7)
        if result.returncode:
            raise RuntimeError(result.stderr.strip())
        pid = int(result.stdout.strip())
        fd = os.pidfd_open(pid)
        properties = subprocess.check_output(ctl + ["show", unit, "--property=ControlGroup,"
                                              "Delegate,RuntimeMaxUSec,TimeoutStopUSec,ActiveState"],
                                             text=True, timeout=2)
        info = dict(line.split("=", 1) for line in properties.splitlines())
        if any(info.get(k) != v for k, v in dict(Delegate="yes", RuntimeMaxUSec="3s",
                                                 TimeoutStopUSec="2s", ActiveState="active").items()):
            raise RuntimeError(info)
        group = info["ControlGroup"]
        if not group.endswith("/" + unit) or Path(f"/proc/{pid}/cgroup").read_text().strip() != "0::" + group:
            raise RuntimeError("unexpected scope")
        events = Path("/sys/fs/cgroup" + group) / "cgroup.events"
        if "populated 1" not in events.read_text().splitlines():
            raise RuntimeError("no surviving child")
        deadline = start + 5
        if not select.select([fd], [], [], max(0, deadline-time.monotonic()))[0]:
            raise TimeoutError("orphan survived scope deadline")
        while time.monotonic() <= deadline:
            try:
                empty = "populated 0" in events.read_text().splitlines()
            except FileNotFoundError:
                empty = not events.parent.exists()
            elapsed = time.monotonic() - start
            if empty and 2.9 <= elapsed <= 5:
                return dict(elapsed_ms=round(elapsed*1000), empty=True, child_exited=True,
                            runtime=info["RuntimeMaxUSec"], stop_timeout=info["TimeoutStopUSec"])
            if empty:
                raise RuntimeError("unexpected lifecycle duration")
            time.sleep(.02)
        raise TimeoutError("scope remained populated")
    finally:
        if fd is not None:
            os.close(fd)
        for action in ("stop", "reset-failed"):
            subprocess.run(ctl + [action, unit], capture_output=True, timeout=6)


if __name__ == "__main__":
    if sys.argv[1:] == ["--supervisor"]:
        supervisor()
    print(json.dumps(drill(), sort_keys=True))
