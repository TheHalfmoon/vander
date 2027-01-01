"""Run on Linux with python3 -B compare.py > measurements.json."""
import json
import os
import platform
import random
import signal
import subprocess as sp
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from time import perf_counter_ns as clock

from worker import process

HERE = Path(__file__).resolve().parent
KINDS = dict(s="schedule", m="meter", b="budget", l="lifecycle",
             u="ingest", q="request", j="stream", h="supervise")
N = 128


def corpus(kind):
    rng = random.Random(321)
    rows = [[0]*128, [15]*128, list(range(16))*8, [10]*20+[1]*108]
    rows += [rng.choices(range(16), k=128) for _ in range(N-len(rows))]
    for row in rows:
        result = process(kind, row)
        payload = result if isinstance(result, str) else " ".join(map(str, result))
        yield kind.encode() + bytes(x+97 for x in row) + b"\n", (payload+"\n").encode()


def trial(command, records, count):
    barrier = Barrier(count, timeout=20)

    def worker():
        start = clock()
        with sp.Popen(command, stdin=sp.PIPE, stdout=sp.PIPE) as child:
            try:
                if child.stdout.readline() != b"ready\n":
                    raise RuntimeError("startup")
                startup = clock()-start

                def send(record):
                    line, expected = record
                    child.stdin.write(line)
                    child.stdin.flush()
                    if child.stdout.read(len(expected)) != expected:
                        raise ValueError((command, line))
                for record in records[:4]:
                    send(record)
                barrier.wait()
                latency = []
                begin = clock()
                for record in records:
                    t = clock()
                    send(record)
                    latency.append(clock()-t)
                end = clock()
                status = Path(f"/proc/{child.pid}/status").read_text()
                rss = int(status.split("VmRSS:")[1].split()[0])
                peak = int(status.split("VmHWM:")[1].split()[0])
                child.stdin.close()
                if child.stdout.read():
                    raise ValueError("trailing output")
                _, code, usage = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(code)
                if child.returncode:
                    raise RuntimeError(command)
                return dict(ready_ns=startup, cpu_s=usage.ru_utime+usage.ru_stime,
                            rss_kib=rss, peak_kib=peak, begin=begin, end=end,
                            latency_ns=latency)
            except BaseException:
                barrier.abort()
                child.kill()
                raise

    with ThreadPoolExecutor(count) as pool:
        runs = list(pool.map(lambda _: worker(), range(count)))
    duration = max(r["end"] for r in runs)-min(r["begin"] for r in runs)
    latencies = sorted(x for r in runs for x in r["latency_ns"])
    batches = len(latencies)
    return dict(workers=count, errors=0, batches=batches, batches_s=round(batches*1e9/duration, 1),
                p50_p95_p99_ns=[latencies[(batches*p+99)//100-1] for p in (50,95,99)],
                runs=runs)


def main(tmp):
    os.chdir(HERE)
    os.environ.update(GOCACHE=str(tmp/"go-cache"), GOPROXY="off", GOTOOLCHAIN="local",
                      GOENV="off", GOMAXPROCS="2", CGO_ENABLED="0")
    data = dict(platform=platform.platform(), python=sys.version, cpus=len(os.sched_getaffinity(0)),
                builds={}, results={})
    commands = {mode: [sys.executable, "-B", "worker.py", mode] for mode in ("current", "fast")}
    for name, args, version in [
        ("go", "go build -trimpath -o", "go version"),
        ("rust", "rustc -O -o", "rustc --version"),
        ("c", "gcc -std=c17 -Wall -Wextra -Werror -O3 -o", "gcc --version"),
        ("checked", "gcc -Wall -Wextra -Werror -O1 -g -fsanitize=address,undefined "
                    "-fno-sanitize-recover=all -fno-omit-frame-pointer -no-pie -o", "gcc --version")
    ]:
        target = tmp/name
        source = {"go":"worker.go", "rust":"worker.rs"}.get(name, "meter.c")
        start = clock()
        sp.run([*args.split(), target, source], check=True)
        data["builds"][name] = dict(ns=clock()-start, bytes=target.stat().st_size,
                                    version=sp.check_output(version.split(), text=True).splitlines()[0])
        commands[name] = [str(target)]
    checked = commands.pop("checked")
    for invalid in (b"m\n", b"x\n", b"ma", b"m\x00\n", b"mq\n", b"m"+b"a"*129+b"\n"):
        p = sp.run(checked, input=invalid, capture_output=True)
        if (p.returncode, p.stdout, p.stderr) != (2, b"ready\n", b""):
            raise ValueError(p)
    data["sanitized"] = trial(checked, list(corpus("m")), 1)
    for kind, label in KINDS.items():
        records = list(corpus(kind))
        data["results"][label] = {
            name: [trial(cmd, records, n) for n in (1, 4)]
            for name, cmd in commands.items() if name != "c" or kind == "m"}
    json.dump(data, sys.stdout)
    print()


if __name__ == "__main__":
    signal.alarm(180)
    with tempfile.TemporaryDirectory() as folder:
        main(Path(folder))
