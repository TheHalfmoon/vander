"""Ephemeral cgroup v2 lab only. Run Python directly under systemd-run --user --scope -p Delegate=yes."""
from contextlib import contextmanager, ExitStack
import os
from pathlib import Path
import re
import subprocess
import sys
import time

CG = Path("/sys/fs/cgroup")
CONTROLLERS = ("cpu", "memory", "pids")
LIMITS = {"memory.max": str(1 << 30), "memory.swap.max": "0",
          "pids.max": "64", "cpu.max": "100000 100000"}


def require(condition, reason):
    if not condition:
        raise PermissionError(reason)


def read(path):
    return path.read_text(encoding="ascii").strip()


def write(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW)
    try:
        data = (str(value) + "\n").encode("ascii")
        require(os.write(fd, data) == len(data), "incomplete cgroup write")
    finally:
        os.close(fd)


def own_unit():
    require(sys.platform == "linux" and os.getuid() == os.geteuid() != 0, "unprivileged Linux required")
    uid, pid = os.getuid(), os.getpid()
    line = read(Path("/proc/self/cgroup"))
    prefix = f"/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/"
    require(re.fullmatch("0::" + re.escape(prefix) + rf"run-p{pid}-i[0-9]+\.scope", line),
            "launch directly in a fresh delegated user scope")
    relative = line[3:]
    unit = CG / relative.lstrip("/")
    output = subprocess.check_output(
        ["/usr/bin/systemctl", "--user", "show", unit.name, "--no-pager", "-p",
         "Delegate,Transient,InvocationID,ActiveState,ControlGroup,DelegateControllers"],
        text=True, timeout=5)
    props = dict(x.split("=", 1) for x in output.splitlines())
    invocation = os.environ.get("INVOCATION_ID", "")
    require(re.fullmatch("[0-9a-f]{32}", invocation) and props.get("InvocationID") == invocation
            and props.get("Delegate") == props.get("Transient") == "yes"
            and props.get("ActiveState") == "active" and props.get("ControlGroup") == relative,
            "scope identity or delegation mismatch")
    require(unit.resolve() == unit and (CG / "cgroup.controllers").is_file()
            and all(path.stat().st_uid == uid for path in
                    (unit, unit / "cgroup.procs", unit / "cgroup.subtree_control")),
            "scope ownership")
    require(read(unit / "cgroup.procs") == str(pid)
            and not read(unit / "cgroup.subtree_control")
            and not any(path.is_dir() for path in unit.iterdir()), "scope already used")
    require(set(CONTROLLERS) <= set(read(unit / "cgroup.controllers").split()), "missing controllers")
    hierarchy = [CG, *reversed(list(unit.parents)[:len(unit.relative_to(CG).parts)-1]), unit]
    io = dict(requested="io" in props.get("DelegateControllers", "").split(),
              available={str(p.relative_to(CG)): "io" in read(p / "cgroup.controllers").split()
                         for p in hierarchy}, enabled=False)
    return unit, io


def stats(path):
    return {key: int(value) for key, value in (line.split() for line in read(path).splitlines())}


class Scope:
    def __init__(self, supervisor, vmm, io):
        self.supervisor, self.vmm, self.io = supervisor, vmm, io
        self.active = True
        self.attached = None

    def _validate(self):
        require(self.active and all(read(self.vmm / name) == value for name, value in LIMITS.items()),
                "scope closed or limits changed")

    def attach(self, pid):
        """Move one private, unreaped direct child before boot. Caller must not race fork or reap."""
        self._validate()
        require(type(pid) is int and pid > 1, "invalid child")
        if self.attached is not None:
            require(not (Path("/proc") / str(self.attached)).exists()
                    and stats(self.vmm / "cgroup.events")["populated"] == 0, "previous child not reaped")
        proc = Path("/proc") / str(pid)
        status = dict(line.split(":", 1) for line in read(proc / "status").splitlines())
        require(int(status["PPid"]) == os.getpid() and proc.stat().st_uid == os.getuid()
                and read(proc / "cgroup") == read(Path("/proc/self/cgroup"))
                and set(read(self.supervisor / "cgroup.procs").split()) == {str(pid), str(os.getpid())}
                and not read(self.vmm / "cgroup.procs")
                and all(not read(path) for path in (proc / "task").glob("*/children")),
                "expected sole child with no descendants in supervisor")
        write(self.vmm / "cgroup.procs", pid)
        self.attached = pid
        require(read(self.vmm / "cgroup.procs") == str(pid), "child attachment failed")

    def measure(self):
        self._validate()
        return dict(memory_peak_bytes=int(read(self.vmm / "memory.peak")),
                    memory_current_bytes=int(read(self.vmm / "memory.current")),
                    memory_events=stats(self.vmm / "memory.events"),
                    pids_current=int(read(self.vmm / "pids.current")),
                    pids_events=stats(self.vmm / "pids.events"),
                    cpu_stat=stats(self.vmm / "cpu.stat"), io=self.io,
                    limits={k: read(self.vmm / k) for k in LIMITS})


def remove_vmm(path):
    # A failed caller must never leave a running VMM or move it back outside its limits.
    if stats(path / "cgroup.events")["populated"]:
        write(path / "cgroup.kill", 1)
        until = time.monotonic() + 2
        while stats(path / "cgroup.events")["populated"]:
            if time.monotonic() >= until:
                raise RuntimeError("VMM cleanup timed out")
            time.sleep(.01)
    path.rmdir()


@contextmanager
def delegated():
    unit, io = own_unit()
    supervisor, vmm = unit / "supervisor", unit / "firecracker"
    control = unit / "cgroup.subtree_control"
    with ExitStack() as cleanup:
        supervisor.mkdir()
        cleanup.callback(supervisor.rmdir)
        write(supervisor / "cgroup.procs", os.getpid())
        cleanup.callback(write, unit / "cgroup.procs", os.getpid())
        write(control, " ".join("+" + name for name in CONTROLLERS))
        cleanup.callback(write, control, " ".join("-" + name for name in CONTROLLERS))
        require(set(read(control).split()) == set(CONTROLLERS), "unexpected enabled controllers")
        vmm.mkdir()
        cleanup.callback(remove_vmm, vmm)
        for name, value in LIMITS.items():
            write(vmm / name, value)
        scope = Scope(supervisor, vmm, io)
        cleanup.callback(setattr, scope, "active", False)
        scope.measure()
        yield scope
