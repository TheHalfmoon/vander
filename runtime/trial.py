"""Disposable cohort exercise for a pair of independently reserved execution IDs."""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import time

from .adapter import Launch
from .firecracker import Journal, Machine, Peer, UnixAPI
from .guardian import exchange, provision
from .meter import read_cpu
from .qualification import inventory, blockers


def measure(scope, pid):
    limits = {field: (scope / field).read_text("ascii").split() for field in
              ("memory.max", "cpu.max", "memory.swap.max", "pids.max", "cgroup.procs")}
    if (limits["memory.max"] != [str(4352 << 20)] or limits["memory.swap.max"] != ["0"]
            or limits["cpu.max"] != ["200000", "100000"]
            or limits["cgroup.procs"] != [str(pid)] or not 1 <= int(limits["pids.max"][0]) <= 256):
        raise PermissionError("dedicated cgroup limits or process ownership mismatch")
    return read_cpu(scope)


@contextmanager
def cleanup(action):
    try:
        yield
    except BaseException as original:
        try:
            action()
        except BaseException as secondary:
            original.add_note(f"cleanup failed: {type(secondary).__name__}")
        raise
    else:
        action()


def finish(journal, key):
    try:
        fence = exchange("fence-and-clean", key)
        if fence["fenced"] is not True or fence["owners"] != [] or fence["clean"] is not True:
            raise RuntimeError("unconfirmed cleanup, quarantine")
    except BaseException:
        journal._set(key, "QUARANTINE")
        raise
    journal._set(key, "RETIRED")


def run_one(journal, key, host, image, source=None):
    start = time.monotonic_ns()
    journal.begin(key)
    with cleanup(lambda: finish(journal, key)):
        attested = provision(key, host, image)
        peer = Peer(Path(attested["root"]), attested["uid"], attested["pid"])
        scope = Path("/sys/fs/cgroup/vander") / key.identity
        if scope.resolve(strict=True) != scope:
            raise PermissionError("unexpected scope")
        baseline = measure(scope, peer.pid)

        def grant(k):
            return exchange("lease", k, pid=peer.pid)["active"] is True

        vm = Machine(UnixAPI(peer, key), key, grant)
        if source:
            exchange("stage-verified-checkpoint", key, source=asdict(source))
            vm.restore()
        else:
            vm.create()
        ready = time.monotonic_ns()
        observed = exchange("inventory", key)["owners"]
        journal.admitted(vm, [Launch(**item) for item in observed])
        if not source:
            vm.pause()
            vm.checkpoint()
            exchange("seal-checkpoint", key)
            vm.resume()
        delta = measure(scope, peer.pid) - baseline
        if delta <= 0:
            raise RuntimeError("no measured CPU time")
        proof = exchange("acceptance", key, cpu_us=delta)
        for check in ("isolation", "watchdog", "meter", "zero_egress"):
            if proof[check] is not True:
                raise PermissionError(check)
        journal.stop(vm)
    return dict(ready_ns=ready-start, cpu_us=delta, total_ns=time.monotonic_ns()-start)


def trial(directory, host, image, first, second):
    import re
    if (first == second or not all(re.fullmatch("[a-zA-Z0-9-]{1,64}", name)
                                   for name in (first, second, host))
            or not re.fullmatch("[0-9a-f]{64}", image)):
        raise ValueError("invalid trial identifiers")
    report = inventory()
    if blockers(report) != ["approved_profile"]:
        raise PermissionError(blockers(report))
    cold = Launch(first, 1, report["boot"])
    restore = Launch(second, 2, report["boot"])
    journal = Journal(directory / "trials.sqlite")
    try:
        journal.reserve(cold, restore)

        def discard():
            try:
                exchange("delete-checkpoint", cold)
            except BaseException:
                journal._set(cold, "QUARANTINE")
                raise

        with cleanup(discard):
            return {"cold": run_one(journal, cold, host, image),
                    "restore": run_one(journal, restore, host, image, cold)}
    finally:
        journal.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    for field in ("host", "image", "first", "second"):
        parser.add_argument(field)
    print(json.dumps(trial(**vars(parser.parse_args()))))
