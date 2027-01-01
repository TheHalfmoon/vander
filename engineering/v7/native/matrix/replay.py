"""Linux-only local replay of the existing line-protocol workers."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import shutil
import subprocess as sp
import sys
import tempfile
from threading import Barrier
from time import perf_counter_ns as now

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT/"native"))
from worker import process


def fixture(seed):
    rng = random.Random(seed)
    for i in range(1000):
        kind = "lu"[i % 2]
        values = rng.choices(range(16), k=100)
        line = kind.encode() + bytes(x + 97 for x in values) + b"\n"
        reference = " ".join(map(str, process(kind, values))) + "\n"
        yield line, reference.encode()


def digest(items):
    return hashlib.sha256(b"".join(items)).hexdigest()


def prepare(tmp):
    # Stage the exact worker and imported repository modules on Linux storage.
    paths = {ROOT/"native/worker.py", ROOT/"docs/vander/api.json"}
    for module in list(sys.modules.values()):
        path = getattr(module, "__file__", None)
        if path and Path(path).is_relative_to(ROOT):
            paths.add(Path(path))
    for path in paths:
        dest = tmp/path.relative_to(ROOT)
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(path, dest)
    commands = {name: [sys.executable, "-B", tmp/"native/worker.py", name]
                for name in ("current", "fast")}
    for ext in ("go", "rs"):
        shutil.copyfile(ROOT/f"native/worker.{ext}", tmp/f"worker.{ext}")
    os.chdir(tmp)
    # Only the training build has profiling hooks. Keep Go line numbers unchanged.
    source = Path("worker.go").read_text()
    trainer = source.replace("import (", 'import ("runtime/pprof";', 1).replace(
        "func main() {", 'func main() { f,err:=os.Create("train.pprof"); '
        'if err!=nil {panic(err)}; defer f.Close(); '
        'if err:=pprof.StartCPUProfile(f); err!=nil {panic(err)}; '
        'defer pprof.StopCPUProfile()', 1)
    Path("train.go").write_text(trainer)
    sp.run(["go", "build", "-trimpath", "-pgo=off", "-o", "train", "train.go"], check=True)
    training = b"".join(line for line, _ in fixture(322))
    with sp.Popen(["./train"], stdin=sp.PIPE, stdout=sp.DEVNULL) as proc:
        for _ in range(250):
            proc.stdin.write(training)
        proc.stdin.close()
        if proc.wait(timeout=30):
            raise RuntimeError("training")
    profile = sp.check_output(["go", "tool", "pprof", "-top", "./train", "train.pprof"],
                              text=True)
    if "main.main" not in profile:
        raise ValueError("missing profile")
    sizes = {}
    for name, args in (("go", ["go", "build", "-trimpath", "-pgo=off", "-o", "go", "worker.go"]),
                       ("pgo", ["go", "build", "-trimpath", "-pgo=train.pprof",
                                "-o", "pgo", "worker.go"]),
                       ("rust", ["rustc", "-O", "-o", "rust", "worker.rs"])):
        sp.run(args, check=True)
        commands[name] = [tmp/name]
        sizes[name] = (tmp/name).stat().st_size
    return commands, sizes, profile.splitlines()[:12]


def run(command, n, corpus):
    ready = Barrier(n, timeout=60)
    finished = Barrier(n, timeout=60)

    def worker(index):
        start = now()
        with sp.Popen(command, stdin=sp.PIPE, stdout=sp.PIPE) as proc:
            try:
                if proc.stdout.readline() != b"ready\n":
                    raise RuntimeError("launch")
                startup = now()-start

                def exchange(i):
                    line, expected = corpus[i]
                    proc.stdin.write(line)
                    proc.stdin.flush()
                    if proc.stdout.readline() != expected:
                        raise ValueError(command, index, i)

                for i in range(4):
                    exchange(i)
                # Contiguous slices preserve both kinds even at even concurrency.
                lo, hi = index*len(corpus)//n, (index+1)*len(corpus)//n
                latency = []
                ready.wait()
                begin = now()
                for i in range(lo, hi):
                    tick = now()
                    exchange(i)
                    latency.append(now()-tick)
                end = now()
                finished.wait()
                status = Path(f"/proc/{proc.pid}/status").read_text()
                rss = int(status.split("VmRSS:")[1].split()[0])
                proc.stdin.close()
                if proc.stdout.read():
                    raise ValueError("excess bytes")
                _, code, usage = os.wait4(proc.pid, 0)
                proc.returncode = os.waitstatus_to_exitcode(code)
                if proc.returncode:
                    raise RuntimeError(command)
                return begin, end, rss, usage.ru_utime+usage.ru_stime, startup, latency
            except BaseException:
                ready.abort()
                finished.abort()
                proc.kill()
                raise

    with ThreadPoolExecutor(n) as pool:
        rows = list(pool.map(worker, range(n)))
    duration = max(r[1] for r in rows) - min(r[0] for r in rows)
    times = sorted(t for r in rows for t in r[5])
    if len(times) != 1000:
        raise ValueError("incomplete coverage")
    return dict(records_s=round(100000*1e9/duration), duration_ns=duration,
                p50_p95_p99_ns=[times[i] for i in (499, 949, 989)],
                cpu_s=round(sum(r[3] for r in rows), 6), rss_kib=sum(r[2] for r in rows),
                slowest_start_ns=max(r[4] for r in rows), verified_batches=len(times))


def main(tmp):
    os.environ.update(GOMAXPROCS="1", GOENV="off",
                      GOTOOLCHAIN="local", GOPROXY="off", CGO_ENABLED="0")
    os.environ.setdefault("GOCACHE", str(tmp/"cache"))
    corpus = list(fixture(321))
    commands, sizes, profile = prepare(tmp)
    summary = dict(platform=platform.platform(), python=sys.version,
                   go=sp.check_output(["go", "version"], text=True).strip(),
                   rust=sp.check_output(["rustc", "--version"], text=True).strip(),
                   affinity=sorted(os.sched_getaffinity(0)), sizes=sizes, training=profile,
                   input_sha256=digest(x for x, _ in corpus),
                   expected_sha256=digest(y for _, y in corpus),
                   expected_bytes=sum(len(y) for _, y in corpus), runs=[])
    names = list(commands)
    for n in (1, 16, 64):
        for i in range(5):
            for mode in names[i:]+names[:i]:
                result = run(commands[mode], n, corpus)
                summary["runs"].append(dict(workers=n, rep=i, mode=mode, **result))
            print(n, i, file=sys.stderr, flush=True)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(Path(folder))
