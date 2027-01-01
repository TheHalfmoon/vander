"""Single trusted workload in a transient delegated user scope. Never a general guest launcher."""
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import sys
import tempfile
import time
from contextlib import ExitStack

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
    if action not in ("boot", "run", "pause", "resume", "sample", "stop"):
        raise ProtocolError("action")
    if data is not None and (action != "run" or type(data) is not list or not 1 <= len(data) <= 256
                             or any(type(x) is not int or abs(x) > 1_000_000 for x in data)):
        raise ProtocolError("data")
    return action, data


def prepare(assets, root):
    from .initrd import build
    for tool in ("firecracker", "jailer"):
        smoke.stage(assets / tool, root / tool, smoke.LOCK["members"][tool + "-v1.19.0-x86_64"],
                    executable=tool == "firecracker")
    smoke.stage(assets / "vmlinux", root / "kernel", smoke.ELF_PIN)
    private = root / "modules"
    private.mkdir()
    for module in module_files(assets / "modules"):
        shutil.copyfile(module, private / module.name)
    build(root / "initrd", modules=module_files(private), workload=True)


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
            self.launch(False)
        elif action == "pause" and self.guest:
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
        elif action == "run" and self.guest:
            from .payload import execute
            self.mark("import")
            result = execute(self.guest, data)
            self.mark("vsock")
            smoke.require(type(result) is dict, "unexpected guest result")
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
        return dict(ok=True, cpu_us=cpu, elapsed_us=smoke.elapsed(self.started),
                    snapshot_bytes=self.size, peak_bytes=reading["memory_peak_bytes"],
                    pids=pids, result=result, timing_us=self.timings)


def serve(assets):
    smoke.require(os.uname().machine == "x86_64" and os.getuid() != 0, "unprivileged x86_64 required")
    smoke.bounded_unit()
    smoke.require(shutil.disk_usage("/tmp").free > 768 * smoke.MIB, "disk space")
    with delegated() as scope, tempfile.TemporaryDirectory(prefix="vander-cell-", dir="/tmp") as tmp:
        root = Path(tmp)
        start = time.monotonic_ns()
        prepare(assets, root)
        prepare_us = smoke.elapsed(start)
        with smoke.sampling(scope, {}), ExitStack() as instances:
            cell = Cell(scope, root, instances)
            while True:
                frame = sys.stdin.buffer.readline(8193)
                if not frame:
                    return
                action, data = parse(frame)
                response = cell.command(action, data)
                if action == "boot":
                    response["timing_us"]["prepare"] = prepare_us
                if action == "stop":
                    break
                print(json.dumps(response, allow_nan=False), flush=True)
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
        if len(sys.argv) != 2:
            raise ProtocolError("assets directory required")
        serve(Path(sys.argv[1]).resolve(strict=True))
    except Exception as exc:
        code = ("DEADLINE" if isinstance(exc, TimeoutError) else
                "INVALID" if isinstance(exc, ValueError) else "CELL_FAILED")
        print(json.dumps(dict(ok=False, error=code)), flush=True)
        raise SystemExit(1)
    finally:
        signal.alarm(0)
