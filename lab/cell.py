"""Single trusted workload in a transient delegated user scope. Never a general guest launcher."""
import json
import fcntl
import os
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, nullcontext

from . import smoke
from .scope import delegated
from supply.dev_modules import module_files
from runtime.upstream_memory import can_place


class ProtocolError(ValueError):
    pass


def parse(frame):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ProtocolError("duplicate field")
        return dict(pairs)

    if len(frame) > 8192 or not frame.endswith(b"\n"):
        raise ProtocolError("frame size")
    obj = json.loads(frame.decode("utf8"), object_pairs_hook=unique)
    if type(obj) is not dict or obj.keys() - {"action", "data"}:
        raise ProtocolError("fields")
    action, data = obj.get("action"), obj.get("data")
    if action == "tty":
        from .payload import tty_frame
        try:
            tty_frame(data)
        except ValueError as exc:
            raise ProtocolError("data") from exc
        return action, data
    if action not in ("boot", "run", "pause", "resume", "sample", "stop"):
        raise ProtocolError("action")
    if action == "boot" and data is not None:
        from .checkpoint import validate
        validate(data)
        return action, data
    if data is not None and (action != "run" or type(data) is not list or not 1 <= len(data) <= 256
                             or any(type(x) is not int or abs(x) > 1_000_000 for x in data)):
        raise ProtocolError("data")
    return action, data


def prepare(assets, root):
    from .initrd import build
    from supply.provenance import verify_assets, verify_initrd
    verify_assets(assets)
    for tool in ("firecracker", "jailer"):
        smoke.stage(assets / tool, root / tool, smoke.LOCK["members"][tool + "-v1.19.0-x86_64"],
                    executable=tool == "firecracker")
    smoke.stage(assets / "vmlinux", root / "kernel", smoke.ELF_PIN)
    private = root / "modules"
    private.mkdir()
    for module in module_files(assets / "modules"):
        shutil.copyfile(module, private / module.name)
    build(root / "initrd", modules=module_files(private), workload=True)
    verify_initrd(root / "initrd", workload=True)


IMAGES = ("firecracker", "jailer", "kernel", "initrd")
SEALS = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SEAL


class Template:
    """Controller-owned, read-only anonymous images. No mutable guest state."""

    def __init__(self, assets):
        start = time.monotonic_ns()
        self.fds = []
        with ExitStack() as resources:
            with tempfile.TemporaryDirectory(prefix="vander-build-", dir="/tmp") as tmp:
                root = Path(tmp)
                # Keep compiler lookup and inputs independent of the controller's environment.
                subprocess.run(["/usr/bin/python3", "-B", "-c",
                                "import os, sys; from pathlib import Path; from lab.cell import prepare; "
                                "os.umask(0o077); prepare(Path(sys.argv[1]), Path(sys.argv[2]))",
                                assets, root], cwd=Path(__file__).resolve().parents[1],
                               env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
                               stdin=subprocess.DEVNULL, check=True, timeout=20)
                self.build_us = smoke.elapsed(start)
                self.initrd_sha256 = smoke.digest(root / "initrd")
                for name in IMAGES:
                    fd = os.memfd_create("vander-" + name, os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
                    resources.callback(os.close, fd)
                    self.fds.append(fd)
                    with (root / name).open("rb") as src, os.fdopen(fd, "wb", closefd=False) as dst:
                        shutil.copyfileobj(src, dst)
                    fcntl.fcntl(fd, fcntl.F_ADD_SEALS, SEALS)
            self.prepare_us = smoke.elapsed(start)
            self.resources = resources.pop_all()

    def close(self):
        self.resources.close()


def materialize(root, initrd_sha256, fds):
    """Open independent file descriptions for concurrent copies. Verify final bytes."""
    members = smoke.LOCK["members"]
    expected = (members["firecracker-v1.19.0-x86_64"], members["jailer-v1.19.0-x86_64"],
                smoke.ELF_PIN, initrd_sha256)
    copy_us = 0
    verify_us = 0
    for name, fd, digest in zip(IMAGES, fds, expected, strict=True):
        start = time.monotonic_ns()
        smoke.require(fd > 2 and fcntl.fcntl(fd, fcntl.F_GET_SEALS) & SEALS == SEALS,
                      "unsealed image")
        smoke.require(0 < os.fstat(fd).st_size < 128 * smoke.MIB, "artifact size")
        dest = root / name
        with open(f"/proc/self/fd/{fd}", "rb") as src, dest.open("xb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        os.close(fd)
        dest.chmod(0o500 if name == "firecracker" else 0o400)
        copy_us += smoke.elapsed(start)
        start = time.monotonic_ns()
        smoke.require(smoke.digest(dest) == digest, "artifact mismatch")
        verify_us += smoke.elapsed(start)
    return dict(copy=copy_us, artifact_verify=verify_us)


class Cell:
    def __init__(self, scope, root, instances):
        self.scope, self.root, self.instances = scope, root, instances
        self.nonce = secrets.token_hex(16)
        self.files = [root / "state", root / "memory"]
        self.started = self.guest = None
        self.generation = self.size = self.cpu = 0

    def mark(self, name):
        now = time.monotonic_ns()
        self.timings[name] = (now - self.last_mark) // 1000
        self.last_mark = now

    def launch(self, restore):
        smoke.require(can_place(1024), "insufficient host memory headroom")
        self.generation += 1
        self.guest = self.instances.enter_context(smoke.instance(
            self.scope, self.root, f"lab-{self.generation}", self.nonce, {}))
        self.mark("process_api")
        if restore:
            smoke.require(self.hashes == [smoke.digest(p) for p in self.files], "snapshot mismatch")
            self.mark("verify")
            self.guest.load()
            self.mark("load")
            self.guest.resume()
            self.mark("unpause")
            self.guest.wait(self.tick)
            self.guest.restored_ok()
            self.mark("tick")
            self.discard()
            self.mark("discard")
        else:
            self.guest.boot(linked=True)
            self.mark("configure_start")
            self.guest.wait()
            self.mark("kernel_to_ready")
            self.guest.wait(-1)
            self.mark("tick")
        self.guest.ping()
        self.mark("ping")

    def discard(self):
        for path in self.files:
            path.unlink(missing_ok=True)
        self.size = 0

    def reap(self):
        self.instances.close()
        self.guest = None
        (self.root / "guest.sock").unlink(missing_ok=True)

    def command(self, action, data):
        self.timings = {}
        self.last_mark = time.monotonic_ns()
        result = None
        if self.started is None:
            if action != "boot":
                raise ProtocolError("boot required")
            self.started = time.monotonic_ns()
            if data is not None:
                from .checkpoint import adopt
                adopt(self, data)
            self.launch(data is not None)
        elif action == "pause" and self.guest:
            # Refuse before freezing if there is no space for RAM and state.
            if shutil.disk_usage(self.root).free < (smoke.RAM + 64) * smoke.MIB:
                return dict(self.command("sample", None), refusal="SNAPSHOT_SPACE")
            self.guest.pause()
            self.tick = self.guest.ticks()[-1]
            self.mark("quiesce")
            self.guest.save()
            self.mark("save")
            self.reap()
            self.mark("reap")
            smoke.require(self.files[1].stat().st_size == smoke.RAM * smoke.MIB, "memory size")
            self.hashes = [smoke.digest(p) for p in self.files]
            self.size = sum(p.stat().st_size for p in self.files)
            self.mark("hash")
        elif action == "resume" and self.guest is None and self.size:
            self.launch(True)
        elif action in ("run", "tty") and self.guest:
            from .payload import execute, terminal
            self.mark("import")
            result = execute(self.guest, data) if action == "run" else terminal(self.guest, data)
            self.mark("vsock")
            smoke.require(type(result) is (dict if action == "run" else str), "unexpected guest result")
        elif action == "stop":
            self.reap()
            self.discard()
            self.mark("reap")
        elif action != "sample":
            raise ProtocolError("invalid transition")
        if self.guest:
            smoke.require(self.guest.process.poll() is None, "lost guest")
        reading = smoke.clean(self.scope)
        cpu = reading["cpu_stat"]["usage_usec"]
        pids = reading["pids_current"]
        smoke.require(cpu >= self.cpu and (pids > 0) == bool(self.guest), "measurement mismatch")
        self.cpu = cpu
        from .checkpoint import describe
        return dict(checkpoint=describe(self) if action == "pause" else None,
                    ok=True, cpu_us=cpu, elapsed_us=smoke.elapsed(self.started),
                    snapshot_bytes=self.size, peak_bytes=reading["memory_peak_bytes"],
                    pids=pids, result=result, timing_us=self.timings)


def serve(assets, prebuilt=None, announce=False, guarded=None):
    smoke.require(os.uname().machine == "x86_64" and os.getuid() != 0, "unprivileged x86_64 required")
    smoke.bounded_unit()
    smoke.require(shutil.disk_usage("/tmp").free > 768 * smoke.MIB, "disk space")
    # The outer guardian also cleans the directory after a hard sidecar failure.
    workspace = (nullcontext(guarded) if guarded is not None else
                 tempfile.TemporaryDirectory(prefix="vander-cell-", dir="/tmp"))
    with delegated() as scope, workspace as tmp:
        root = Path(tmp)
        start = time.monotonic_ns()
        phases = {}
        if prebuilt is None:
            prepare(assets, root)
        else:
            phases = materialize(root, *prebuilt)
        prepare_us = smoke.elapsed(start)
        with smoke.sampling(scope, {}), ExitStack() as instances:
            cell = Cell(scope, root, instances)
            if announce:
                print('{"prepared":true}', flush=True)
            while True:
                frame = sys.stdin.buffer.readline(8193)
                if not frame:
                    return
                action, data = parse(frame)
                response = cell.command(action, data)
                if action == "boot":
                    response["timing_us"]["prepare"] = prepare_us
                    response["timing_us"].update(phases)
                if action == "stop":
                    break
                print(json.dumps(response, allow_nan=False), flush=True)
    if guarded is None:
        smoke.require(not root.exists(), "cleanup failed")
    print(json.dumps(response), flush=True)


def deadline(*_):
    raise TimeoutError("sidecar deadline")


if __name__ == "__main__":
    os.umask(0o077)
    signal.signal(signal.SIGALRM, deadline)
    signal.signal(signal.SIGTERM, deadline)
    signal.alarm(53)
    try:
        guarded = None
        if sys.argv[1:2] == ["--guarded"]:
            guarded = Path(sys.argv[2])
            del sys.argv[1:3]
            if sys.stdin.buffer.readline(9) != b"prepare\n":
                raise ProtocolError("guardian required")
            if (guarded.parent != Path("/tmp") or not guarded.name.startswith("vander-cell-")
                    or guarded.resolve(strict=True) != guarded or guarded.stat().st_uid != os.getuid()
                    or guarded.stat().st_mode & 0o077 or any(guarded.iterdir())):
                raise ProtocolError("invalid guardian workspace")
        if len(sys.argv) == 3 + len(IMAGES) and sys.argv[1] in ("--sealed", "--pre-stage"):
            serve(None, (sys.argv[2], tuple(map(int, sys.argv[3:]))), sys.argv[1] == "--pre-stage", guarded)
        elif len(sys.argv) == 2:
            serve(Path(sys.argv[1]).resolve(strict=True), guarded=guarded)
        else:
            raise ProtocolError("assets directory required")
    except Exception as exc:
        code = ("DEADLINE" if isinstance(exc, TimeoutError) else
                "INVALID" if isinstance(exc, ValueError) else "CELL_FAILED")
        print(json.dumps(dict(ok=False, error=code)), flush=True)
        raise SystemExit(1)
    finally:
        signal.alarm(0)
