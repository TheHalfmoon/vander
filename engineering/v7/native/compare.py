"""Trusted local experiment. Execute under Linux with Python 3.11+."""
import collections
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import resource
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from control.store import Store, Problem
from runtime.adapter import reconcile

DAY = "2027-01-01"
CLOCK = time.perf_counter_ns


def review():
    path = ROOT / "native/measurements.json"
    old = json.loads(path.read_bytes())
    counts = {name: sum(len(worker["latency_ns"]) for trials in variants.values()
                        for trial in trials for worker in trial["runs"])
              for name, variants in old["results"].items()}
    if sum(counts.values()) != 21120:
        raise ValueError(counts)
    return dict(batches=counts, sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def build(tmp):
    commands = {"inline": None, "pipe": [sys.executable, "-B", str(HERE / "meter.py")]}
    builds = {}
    for name, args in {
        "go": ["go", "build", "-trimpath", "-o", tmp/"go", "go/meter.go"],
        "rust": ["rustc", "--edition=2021", "-O", "meter.rs", "-o", tmp/"rust"],
        "c": ["gcc", "-Wall", "-Wextra", "-Werror", "-O3", "meter.c", "-o", tmp/"c"],
    }.items():
        cmd = [args[0], "version" if name == "go" else "--version"]
        version = subprocess.check_output(cmd, text=True).splitlines()[0]
        t = CLOCK()
        subprocess.run(args, cwd=HERE, check=True)
        builds[name] = dict(ns=CLOCK()-t, bytes=(tmp/name).stat().st_size, version=version)
        commands[name] = [tmp/name]
    for cmd in list(commands.values())[1:]:
        for bad in (bytes(15), struct.pack("<QQ", 10**10+1, 0),
                    struct.pack("<QQ", 0, 10**14+1)):
            result = subprocess.run(cmd, input=bad, capture_output=True, timeout=5)
            if result.returncode <= 0 or result.stdout:
                raise RuntimeError("expected clean rejection", cmd)
    return commands, builds


def seed(path):
    store = Store(path, "x"*32)
    with store.tx() as db:
        for bid, cap in (("main", 100000), ("below", store.hold-1), ("exact", store.hold)):
            db.execute("INSERT INTO boxes VALUES(?,'demo-task','READY',1,1,0,NULL,NULL)", (bid,))
            db.execute("INSERT INTO budgets(id,cap) VALUES(?,?)", ("box/"+bid, cap))
    return store


def records():
    rng = random.Random(321)
    for i in range(96):
        bid = ("below", "exact", "exact")[i] if i < 3 else "main"
        seen, fence = (([1], False), ([1], False), ([], True), ([], False),
                       ([2], False), ([1, 1], False), ([], True), ([1], False))[i % 8]
        yield bid, seen, fence, rng.randrange(1000001), rng.randrange(4096000001)


def step(store, i, record):
    bid, seen, fence, cpu, ram = record
    try:
        with store.tx() as db:
            def box():
                return db.execute("SELECT * FROM boxes WHERE id=?", (bid,)).fetchone()

            if not box()["hold_day"]:
                store.reserve(db, box(), DAY)
            action = reconcile(1, seen, fence)
            if action == "ADOPT":
                store.settle(db, box(), str(i), DAY, cpu, ram)
            elif action == "RETIRED":
                store.release(db, box())
            if bool(box()["hold_day"]) != (action == "QUARANTINE"):
                raise ValueError("hold state", i)
            return action
    except Problem as exc:
        if exc.body["code"] != "BUDGET" or bid not in ("below", "exact"):
            raise
        return "DENIED"


def snapshot(store):
    with store.tx() as db:
        return {name: [tuple(r) for r in db.execute(f"SELECT * FROM {name} ORDER BY rowid")]
                for name in ("boxes", "movements", "budgets", "journal", "audit", "outbox")}


def interrupted(tmp, cmd):
    """Lose the helper after reservation, reopen and replay settlement."""
    path = tmp / "interrupt"
    store = seed(path)
    corpus = list(records())
    if step(store, 3, corpus[3]) != "QUARANTINE":
        raise ValueError("missing reservation")
    before = snapshot(store)
    with subprocess.Popen(cmd, stdin=-1, stdout=-1) as child:
        child.kill()
        child.wait()

        def unavailable(c, r):
            return struct.unpack("<Q", child.stdout.read(8))[0]

        store.units = unavailable
        try:
            step(store, 7, corpus[7])
        except struct.error:
            pass
        else:
            raise ValueError("worker loss undetected")
    reopened = Store(path, "x"*32, bootstrap=False)
    if snapshot(reopened) != before or step(reopened, 7, corpus[7]) != "ADOPT":
        raise ValueError("reservation lost or replay failed")
    after = snapshot(reopened)
    if len(after["journal"]) != 1 or any(r[2] for r in after["budgets"]):
        raise ValueError("recovery did not settle once")
    path.unlink()


def cpu():
    return sum(resource.getrusage(resource.RUSAGE_CHILDREN)[:2])


def peak(pid):
    line = next(s for s in Path(f"/proc/{pid}/status").read_text().splitlines()
                if s.startswith("VmHWM:"))
    return int(line.split()[1])


def trial(tmp, name, cmd, corpus):
    path = tmp / "db"
    store = seed(path)
    child_start = cpu()
    t = CLOCK()
    child = subprocess.Popen(cmd, stdin=-1, stdout=-1) if cmd else None
    original = store.units
    values = []

    def units(c, r):
        if child:
            child.stdin.write(struct.pack("<QQ", c, r))
            child.stdin.flush()
            value, = struct.unpack("<Q", child.stdout.read(8))
        else:
            value = original(c, r)
        values.append((c, r, value))
        return value

    try:
        for pair in [(0, 0), (12400000, 4096*6000000), (10**10, 10**14)]:
            if units(*pair) != original(*pair):
                raise ValueError(pair)
        ready = CLOCK()-t
        store.units = units
        samples, actions = [], []
        start = time.process_time_ns()
        wall = CLOCK()
        for i, rec in enumerate(corpus):
            t = CLOCK()
            actions.append(step(store, i, rec))
            samples.append(CLOCK()-t)
        duration = CLOCK()-wall
        parent_cpu = time.process_time_ns()-start
        worker_peak = peak(child.pid) if child else 0
        if child:
            child.stdin.close()
            if child.wait(timeout=5) or child.stdout.read():
                raise RuntimeError("bad exit or excess output")
    finally:
        if child and child.poll() is None:
            child.kill()
            child.wait()
    child_cpu = round((cpu()-child_start)*1e9)
    if actions[:3] != ["DENIED", "ADOPT", "DENIED"]:
        raise ValueError(actions[:3])
    state = snapshot(store)
    if len(state["journal"]) != actions.count("ADOPT") or any(
            held for _, _, held, _ in state["budgets"]):
        raise ValueError("bad settlement")
    path.unlink()
    ordered = sorted(samples)
    return dict(mode=name, ready_ns=ready, parent_cpu_ns=parent_cpu, worker_cpu_ns=child_cpu,
                parent_peak_kib=peak("self"), worker_peak_kib=worker_peak,
                records_s=len(samples)*1e9/duration, latency_ns=samples,
                p50_p95_p99_ns=[ordered[(len(samples)*p-1)//100] for p in (50,95,99)]), (
                    values, actions, state)


def main(tmp):
    prior = review()
    commands, builds = build(tmp)
    for cmd in commands.values():
        if cmd:
            interrupted(tmp, cmd)
    corpus = list(records())
    rows, expected = [], None
    names = list(commands)
    for rep in range(5):
        for name in names[rep:]+names[:rep]:
            row, result = trial(tmp, name, commands[name], corpus)
            if expected is None:
                expected = result
            if result != expected:
                raise ValueError(name, rep, "parity failure")
            rows.append(dict(rep=rep, **row))
    print(json.dumps(dict(prior=prior, host=platform.platform(), python=sys.version,
                          affinity=sorted(os.sched_getaffinity(0)), builds=builds,
                          calls=len(expected[0])-3, actions=collections.Counter(expected[1]),
                          digest=hashlib.sha256(json.dumps(expected).encode()).hexdigest(),
                          runs=rows), indent=1))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(Path(folder))
