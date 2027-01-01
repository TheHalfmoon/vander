"""Guardian-bound Jailer acceptance, read-only host checks and delegated user drills."""
from dataclasses import asdict, dataclass
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile

from supply.origin import LOCK
from .adapter import Launch
from . import guardian
from .firecracker import Journal, Machine, Peer, UnixAPI
from .trial import measure

HELP_SHA256 = "b63240b7dddae506620d55a5314baf921591197c4a3d5a04e541e088a7acef7d"
TOOLS = Path("/opt/vander/v1.19.0")
JAILS = Path("/srv/vander")
CGROUP = Path("/sys/fs/cgroup")
BOOT = Path("/proc/sys/kernel/random/boot_id")
CONTROLLERS = {"cpu", "memory", "pids", "io"}
CAPS = ("CapPrm", "CapEff", "CapInh", "CapAmb")


def _trusted(path, kind):
    info = path.lstat()
    if not kind(info.st_mode) or info.st_uid or info.st_mode & 0o022:
        raise PermissionError(f"unsafe owner, permissions or type: {path}")


def _absent(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return
    raise PermissionError(f"unexpected residue: {path}")


def _counters(path):
    result = {}
    for line in path.read_text("ascii").splitlines():
        field, value = line.split()
        if field in result or not value.isdecimal():
            raise PermissionError("invalid cgroup counters")
        result[field] = int(value)
    return result


def _hierarchy():
    mounts = [line.split() for line in Path("/proc/self/mountinfo").read_text("ascii").splitlines()]
    under = [m for m in mounts if m[4] == str(CGROUP) or m[4].startswith(str(CGROUP) + "/")]
    if len(under) != 1 or under[0][3] != "/" or under[0][under[0].index("-")+1] != "cgroup2":
        raise PermissionError("require one unified host mount without overlays")
    for path in (CGROUP, CGROUP / "vander"):
        _trusted(path, stat.S_ISDIR)
        for field in ("cgroup.controllers", "cgroup.subtree_control"):
            _trusted(path / field, stat.S_ISREG)
            if not CONTROLLERS <= set((path / field).read_text("ascii").split()):
                raise PermissionError(f"incomplete cgroup delegation at {path}")


@dataclass(frozen=True)
class Plan:
    launch: Launch
    uid: int
    gid: int
    major: int
    minor: int
    read_bps: int
    write_bps: int
    read_iops: int
    write_iops: int

    def __post_init__(self):
        if (type(self.launch) is not Launch or type(self.launch.identity) is not str
                or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9-]{0,63}", self.launch.identity)
                or type(self.launch.epoch) is not int or not 1 <= self.launch.epoch < 2**63
                or type(self.launch.boot) is not str
                or not re.fullmatch("[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", self.launch.boot)
                or len(str(self.root / "api.socket").encode()) >= 108):
            raise ValueError("invalid execution identity or socket length")
        for value, minimum, maximum in ((self.uid, 100000, 2**31-1), (self.gid, 100000, 2**31-1),
                                        (self.major, 1, 4095), (self.minor, 0, 2**20-1),
                                        (self.read_bps, 1, 2**63-1), (self.write_bps, 1, 2**63-1),
                                        (self.read_iops, 1, 2**32-2), (self.write_iops, 1, 2**32-2)):
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError("invalid isolation policy")

    @property
    def root(self):
        return JAILS / "firecracker" / self.launch.identity / "root"

    @property
    def parent(self):
        return "vander/" + self.launch.identity

    @property
    def limits(self):
        return {"cpu.max": "200000 100000", "cpu.max.burst": "0",
                "memory.max": str(4352 << 20), "memory.swap.max": "0", "pids.max": "256",
                "io.max": (f"{self.major}:{self.minor} rbps={self.read_bps} wbps={self.write_bps} "
                           f"riops={self.read_iops} wiops={self.write_iops}")}

    def argv(self):
        # Upstream splits every '=' in --cgroup. io.max must already be installed.
        return (str(TOOLS / "jailer"), "--exec-file", str(TOOLS / "firecracker"),
                "--chroot-base-dir", str(JAILS), "--id", self.launch.identity,
                "--uid", str(self.uid), "--gid", str(self.gid), "--new-pid-ns",
                "--cgroup-version", "2", "--parent-cgroup", self.parent,
                "--resource-limit", "no-file=1024", "--", "--api-sock", "/api.socket")

    def prepare(self):
        """Read-only inventory for the independent guardian. Never execute this argv here."""
        if sys.platform != "linux" or LOCK["tag"] != "v1.19.0":
            raise PermissionError("unsupported platform or jailer")
        self.verify_scope()
        for directory in (JAILS, JAILS / "firecracker", TOOLS):
            for item in (directory, *directory.parents):
                info = item.lstat()
                if not stat.S_ISDIR(info.st_mode) or info.st_uid or info.st_mode & 0o022:
                    raise PermissionError("unsafe tool or jail directory")
        _absent(self.root.parent)
        for tool in ("jailer", "firecracker"):
            binary = TOOLS / tool
            info = binary.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid or info.st_mode & 0o6022
                    or not info.st_mode & 0o100 or not 0 < info.st_size < 128*1024**2):
                raise PermissionError("unsafe binary")
            with binary.open("rb") as stream:
                if "security.capability" in os.listxattr(stream.fileno()):
                    raise PermissionError("file capabilities")
                if hashlib.file_digest(stream, "sha256").hexdigest() != LOCK["members"][tool+"-v1.19.0-x86_64"]:
                    raise PermissionError("incorrect release member")
        return dict(launch="HOLD", argv=self.argv(), limits=self.limits, execution=self.launch)

    def _limits(self, scope):
        for field, value in self.limits.items():
            observed = (scope / field).read_text("ascii").split()
            if observed != value.split():
                raise PermissionError("incorrect " + field)

    def verify_scope(self, pid=None):
        """Check a pre-created, empty leaf or the actual post-exec peer. Grants remain external."""
        if BOOT.read_text("ascii").strip() != self.launch.boot:
            raise PermissionError("host reboot")
        _hierarchy()
        scope = CGROUP / self.parent
        _trusted(scope, stat.S_ISDIR)
        for field in (*self.limits, "cgroup.procs", "cgroup.threads", "cgroup.subtree_control",
                      "cgroup.type", "cgroup.freeze", "cgroup.events", "cgroup.stat", "cpu.stat"):
            _trusted(scope / field, stat.S_ISREG)
        self._leaf(scope, pid)
        self._limits(scope)
        if pid is None:
            if (scope / "cgroup.procs").read_text().strip():
                raise PermissionError("scope already occupied")
            return
        if type(pid) is not int or pid <= 1:
            raise PermissionError("bad peer pid")
        proc = Path("/proc") / str(pid)
        self._threads(proc, scope, pid)
        return measure(scope, pid)

    def _leaf(self, scope, pid):
        counts = _counters(scope / "cgroup.stat")
        events = _counters(scope / "cgroup.events")
        if (counts["nr_descendants"] or counts["nr_dying_descendants"] or events["frozen"]
                or events["populated"] != int(pid is not None)
                or (scope / "cgroup.freeze").read_text("ascii").strip() != "0"
                or (scope / "cgroup.type").read_text("ascii").strip() != "domain"
                or (scope / "cgroup.subtree_control").read_text("ascii").strip()):
            raise PermissionError("not a dedicated active domain leaf")

    def _threads(self, proc, scope, pid):
        # Credentials, namespace PID and syscall filters are per task.
        def members():
            return set((scope / "cgroup.threads").read_text("ascii").split())

        tids = members()
        if str(pid) not in tids or len(tids) > 256:
            raise PermissionError("invalid task membership")
        for tid in tids:
            if not re.fullmatch("[1-9][0-9]*", tid):
                raise PermissionError("invalid tid")
            task = proc / "task" / tid
            fields = dict(line.split(":", 1) for line in (task / "status").read_text("ascii").splitlines())
            ns = fields["NSpid"].split()
            if (fields["Tgid"].strip() != str(pid) or len(ns) != 2 or ns[0] != tid
                    or (tid == str(pid) and ns[1] != "1")
                    or fields["Uid"].split() != [str(self.uid)] * 4
                    or fields["Gid"].split() != [str(self.gid)] * 4
                    or fields["Groups"].strip() or any(int(fields[k], 16) for k in CAPS)
                    or fields["NoNewPrivs"].strip() != "1" or fields["Seccomp"].strip() != "2"
                    or int(fields["Seccomp_filters"]) < 1
                    or (task / "cgroup").read_text("ascii").strip() != "0::/" + self.parent):
                raise PermissionError("peer isolation mismatch")
        if members() != tids:
            raise PermissionError("task membership changed")

    def observe(self, pid, expected_denials=0):
        """Require the root drive and controller to refer to the same device."""
        usage = self.verify_scope(pid)
        disk = self.root / "rootfs"
        if disk.resolve(strict=True) != disk:
            raise PermissionError("aliased backing file")
        info = disk.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_size
                or (os.major(info.st_dev), os.minor(info.st_dev)) != (self.major, self.minor)):
            raise PermissionError("unexpected backing device")
        scope = CGROUP / self.parent
        for name in ("memory.current", "pids.current", "memory.events", "pids.events", "io.stat"):
            _trusted(scope / name, stat.S_ISREG)
        memory = int((scope / "memory.current").read_text("ascii"))
        pids = int((scope / "pids.current").read_text("ascii"))
        if (not 0 < memory <= 4352 << 20 or not 1 <= pids <= 256
                or _counters(scope / "memory.events")["oom_kill"]
                or _counters(scope / "pids.events")["max"] != expected_denials):
            raise PermissionError("invalid running scope")
        device = f"{self.major}:{self.minor}"
        io = {}
        for row in (scope / "io.stat").read_text("ascii").splitlines():
            if not row.strip():
                continue
            name, *counters = row.split()
            if name in io:
                raise PermissionError("duplicate device")
            values = {}
            for pair in counters:
                field, value = pair.split("=")
                if field in values or not value.isdecimal():
                    raise PermissionError("invalid device counter")
                values[field] = int(value)
            io[name] = values
        if device not in io or any(any(r.values()) for d,r in io.items() if d != device):
            raise PermissionError("unverified device activity")
        return dict(cpu_us=usage, memory=memory, pids=pids,
                    **{k:io[device][k] for k in ("rbytes","wbytes","rios","wios")})

    def verify_removed(self):
        """Additional observation after an independent fence. Never delete on uncertain identity."""
        if BOOT.read_text("ascii").strip() != self.launch.boot:
            raise PermissionError("host reboot")
        _hierarchy()
        for path in (JAILS, JAILS / "firecracker"):
            _trusted(path, stat.S_ISDIR)
        _absent(self.root.parent)
        _absent(CGROUP / self.parent)


class Reservations:
    """One exclusive supervisor per host. Never recycle a possibly live principal."""
    def __init__(self, path):
        self._journal = Journal(path)
        self.db = self._journal.db
        self.db.execute("""CREATE TABLE IF NOT EXISTS principals(
          id TEXT PRIMARY KEY, uid INTEGER UNIQUE NOT NULL, gid INTEGER UNIQUE NOT NULL,
          limits TEXT NOT NULL)""")

    def reserve(self, *plans):
        if not plans or any(type(plan) is not Plan for plan in plans):
            raise ValueError("isolation plans required")
        with self.db:
            self.db.executemany("INSERT INTO claims VALUES(?,?,?,'RESERVED')",
                                [(p.launch.identity, p.launch.epoch, p.launch.boot) for p in plans])
            self.db.executemany("INSERT INTO principals VALUES(?,?,?,?)",
                                [(p.launch.identity, p.uid, p.gid, json.dumps(p.limits, sort_keys=True))
                                 for p in plans])

    def state(self, plan):
        if type(plan) is not Plan:
            raise ValueError("isolation plan required")
        saved = self.db.execute("SELECT uid,gid,limits FROM principals WHERE id=?",
                                (plan.launch.identity,)).fetchone()
        if saved != (plan.uid, plan.gid, json.dumps(plan.limits, sort_keys=True)):
            raise PermissionError("principal or policy mismatch")
        return self._journal.state(plan.launch)

    def prepare_once(self, plan):
        self.state(plan)
        key = plan.launch
        self._journal.begin(key)
        try:
            return plan.prepare()
        except BaseException:
            self._journal._set(key, "QUARANTINE")
            raise

    def confirm_cleanup(self, plan, fence):
        if self.state(plan) not in ("STARTING", "STOPPING", "QUARANTINE"):
            raise PermissionError("unexpected cleanup state")
        key = plan.launch
        self._journal._set(key, "QUARANTINE")
        if fence(key) is not True:
            raise PermissionError("independent fence missing")
        plan.verify_removed()
        self._journal._set(key, "RETIRED")


    def drain(self, *plans):
        """Retry interrupted pair cleanup without ever relaunching an owner."""
        pending = []
        for plan in plans:
            if self.state(plan) in ("RESERVED", "RETIRED"):
                continue
            # Persist uncertainty before any RPC, including after a lost start reply.
            self._journal._set(plan.launch, "QUARANTINE")
            pending.append(plan)
        failed = []
        for plan in pending:
            def fenced(key):
                reply = guardian.exchange("fence-and-clean", key)
                return (reply.get("fenced") is True and reply.get("owners") == []
                        and reply.get("clean") is True)
            try:
                self.confirm_cleanup(plan, fenced)
            except Exception as error:
                failed.append(error)
        if failed:
            raise ExceptionGroup("guardian cleanup unconfirmed", failed)

    def qualify_pair(self, left, right, host, image):
        """Two empty scopes, two guardian decisions, two live canaries, no customer grant."""
        plans = left, right
        if (any(self.state(p) != "RESERVED" for p in plans)
                or left.launch.boot != right.launch.boot or left.uid == right.uid
                or left.gid == right.gid or left.launch.identity == right.launch.identity
                or not re.fullmatch("[A-Za-z0-9-]{1,64}",host)
                or not re.fullmatch("[a-f0-9]{64}",image)):
            raise PermissionError("invalid isolation pair")
        if LOCK["launch"] != "QUALIFIED":
            raise PermissionError("release HOLD")
        results = []
        with ExitStack() as stack:
            stack.callback(self.drain, *plans)
            for plan in plans:
                self.prepare_once(plan)
            for plan in plans:
                key = plan.launch
                # The remote guardian, never this client, owns the root invocation.
                policy = dict(uid=plan.uid, gid=plan.gid, limits=plan.limits, root=str(plan.root))
                approved = guardian.exchange("bind-isolation", key, host=host, image=image, policy=policy)
                if approved.get("bound") is not True:
                    raise PermissionError("policy not bound")
                peer = guardian.provision(key,host,image)
                pid = peer["pid"]
                if (type(pid) is not int or pid <= 1 or peer["root"] != str(plan.root)
                        or type(peer.get("uid")) is not int or type(peer.get("gid")) is not int
                        or peer["uid"] != plan.uid or peer.get("gid") != plan.gid
                        or any(pid == old[1] for old in results)):
                    raise PermissionError("owner mismatch")
                # Keep the original task referenced across both observations.
                fd = os.pidfd_open(pid)
                stack.callback(os.close,fd)
                plan.verify_scope(pid)
                machine = Machine(UnixAPI(Peer(plan.root,plan.uid,pid),key),key,
                                  lambda k, pid=pid: guardian.exchange("lease",k,pid=pid)["active"] is True)
                machine.create()
                results.append((machine,pid,fd))
            before = [p.observe(pid) for p,(_,pid,_) in zip(plans,results)]
            owners = [asdict(p.launch) for p in plans]
            # No executable command, arbitrary host path or customer traffic is accepted.
            proof = guardian.exchange("isolation-canary",left.launch,owners=owners)
            if (proof.get("owners") != owners
                or any(type(o["epoch"]) is not int for o in proof["owners"]) or any(proof.get(k) is not True for k in
                ("identity_denied","network_denied","cpu_limited","memory_limited",
                 "pids_limited","io_limited","watchdog"))):
                raise PermissionError("independent canary missing")
            samples = []
            import select
            for plan, (machine,pid,fd), baseline in zip(plans,results,before):
                machine.confirm()
                current = plan.observe(pid, expected_denials=1)
                if (select.select([fd],[],[],0)[0]
                        or any(current[k] <= baseline[k] for k in ("cpu_us","rbytes","rios"))
                        or any(current[k] < baseline[k] for k in ("wbytes","wios"))):
                    raise PermissionError("stale or incomplete canary")
                samples.append(current)
            for machine,_,_ in results:
                machine.stop()
        return dict(samples=samples, launch="HOLD")


def delegated_drill():
    """One disposable delegated development leaf, no jailer or principal changes."""
    from lab.scope import delegated, stats
    from lab.smoke import bounded_unit
    bounded_unit()
    script = """
import hashlib, sys, threading, time
if sys.stdin.buffer.read(1) != b'g':
    raise SystemExit(2)
pool = []
gate = threading.Event()
threading.stack_size(262144)
for _ in range(64):
    thread = threading.Thread(target=gate.wait, args=(4,), daemon=True)
    try:
        thread.start()
    except RuntimeError:
        break
    pool.append(thread)
gate.set()
for thread in pool:
    thread.join()
block = bytes(1024*1024)
def work():
    end = time.monotonic()+0.75
    while time.monotonic() < end:
        hashlib.sha256(block).digest()
runners = [threading.Thread(target=work) for _ in range(3)]
for t in runners:
    t.start()
for t in runners:
    t.join()
print(len(pool))
"""
    with delegated() as scope:
        leaf = scope.vmm
        with subprocess.Popen([sys.executable,"-I","-B","-S","-c",script],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
            try:
                scope.attach(proc.pid)
                output,_ = proc.communicate(b"g",timeout=8)
            except BaseException:
                proc.kill()
                raise
            counters = scope.measure()
            if (proc.returncode or int(output) != 63 or not counters["pids_events"]["max"]
                    or counters["pids_current"] or stats(leaf/"cgroup.events")["populated"]
                    or counters["memory_events"]["oom_kill"] or not counters["memory_peak_bytes"]
                    or not counters["cpu_stat"]["nr_throttled"]):
                raise RuntimeError("incomplete local limit evidence")
    _absent(leaf)
    return dict(pid_limit=64, denied=counters["pids_events"]["max"],
                throttled=counters["cpu_stat"]["nr_throttled"], peak=counters["memory_peak_bytes"],
                removed=True, delegation=delegation(), launch="HOLD")


def delegation():
    """Read the current user's systemd service only. Never request a delegation."""
    uid = os.getuid()
    service = CGROUP / "user.slice" / f"user-{uid}.slice" / f"user@{uid}.service"
    try:
        enabled = set((service / "cgroup.controllers").read_text("ascii").split())
        enabled &= set((service / "cgroup.subtree_control").read_text("ascii").split())
    except OSError:
        return {"observed": False, "missing": sorted(CONTROLLERS)}
    return {"observed": True, "missing": sorted(CONTROLLERS - enabled)}


def probe(assets):
    """Use only private, digest-checked binaries. The expected result is EPERM before exec."""
    if sys.platform != "linux" or 0 in os.getresuid() or 0 in os.getresgid():
        raise PermissionError("ordinary Linux user required")
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines())
    if 0 in os.getgroups() or any(int(status[k], 16) for k in CAPS):
        raise PermissionError("capability-bearing process")
    if LOCK["tag"] != "v1.19.0":
        raise PermissionError("requalify the CLI contract")
    from lab.smoke import stage
    key = Launch("probe-" + secrets.token_hex(12), 1, BOOT.read_text().strip())
    policy = Plan(key, 210000, 210000, 8, 0, 1048576, 1048576, 100, 100)
    if policy.uid in os.getresuid() or policy.gid in (*os.getresgid(), *os.getgroups()):
        raise PermissionError("unsafe probe identity or existing scope")
    _absent(CGROUP / policy.parent)
    with tempfile.TemporaryDirectory(prefix="vander-jailer-", dir="/tmp") as folder:
        root = Path(folder)
        ledger = Reservations(root / "probe.db")
        try:
            ledger.reserve(policy)
            try:
                ledger.prepare_once(policy)
            except OSError as exc:
                denied = type(exc).__name__ + ": " + str(exc)
            else:
                raise PermissionError("unexpected preflight success")
            if ledger.state(policy) != "QUARANTINE":
                raise PermissionError("missing refusal record")
        finally:
            ledger.db.close()
        jails = root / "jails"
        jails.mkdir(mode=0o700)
        for name in ("jailer", "firecracker"):
            stage(Path(assets) / name, root / name, LOCK["members"][name+"-v1.19.0-x86_64"], True)

        def run(*args):
            return subprocess.run([root / "jailer", *args], cwd=root, timeout=5, capture_output=True,
                                  stdin=subprocess.DEVNULL, env={"LANG": "C", "PATH": "/usr/bin:/bin"})

        version = run("--version")
        help_text = run("--help")
        if (version.returncode or help_text.returncode or version.stdout.strip() != b"Jailer v1.19.0"
                or hashlib.sha256(help_text.stdout).hexdigest() != HELP_SHA256):
            raise PermissionError("CLI contract mismatch")
        args = list(policy.argv()[1:])
        args[args.index("--exec-file")+1] = str(root / "firecracker")
        args[args.index("--chroot-base-dir")+1] = str(jails)
        split = args.index("--")
        invalid = run(*args[:split], "--cgroup", "io.max=" + policy.limits["io.max"])
        if invalid.returncode != 1 or b"CgroupFormat(" not in invalid.stderr:
            raise PermissionError("unexpected io.max handling")
        refused = run(*args)
        placeholder = jails / "firecracker" / key.identity / "root/firecracker"
        if (refused.returncode != 1 or b"ChangeFileOwner(" not in refused.stderr
                or b"Operation not permitted" not in refused.stderr
                or not stat.S_ISREG(placeholder.lstat().st_mode) or placeholder.stat().st_size):
            raise PermissionError("unexpected jailer result")
    _absent(root)
    _absent(CGROUP / policy.parent)
    return {"version": "1.19.0", "help_sha256": HELP_SHA256, "direct_io": "CgroupFormat",
            "preflight": denied, "refusal_state": "QUARANTINE", "user_service": delegation(),
            "unprivileged": "ChangeFileOwner/EPERM", "launch": "HOLD", "clean": True}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 -B -m runtime.jailer ASSETS|--delegated-drill")
    result = delegated_drill() if sys.argv[1] == "--delegated-drill" else probe(sys.argv[1])
    print(json.dumps(result, sort_keys=True))
