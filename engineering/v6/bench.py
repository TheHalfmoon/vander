"""Real KVM, loopback HTTP and Python SDK. Use a private native Linux checkout."""
import argparse
import hashlib
import json
import os
import platform
import resource
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engineering.v4.bench import (Service, Server, Client, SDK, OPTIONS, microvm,
                                  require, stats, trial, uid, us)
from control.policy import Limits
from firecracker import summary


class Ready(SDK):
    """One paid, pre-reserved box per client, consumed once. No sharing or refill."""
    def prepare(self):
        self.ticket = self.wait(super().create(**OPTIONS, key=uid()))

    def create(self, *, key, **options):
        require(options == OPTIONS and self.ticket is not None, "single owner")
        op, self.ticket = self.ticket, None
        require(self.inspect(op["resource"])["state"] == "READY", "stale")
        return op


def concurrent(client, barrier, n):
    start = us()
    with client.sandbox(**OPTIONS) as box:
        ready = us()
        barrier.wait(timeout=12)
        for i in range(8):
            result = summary(client, box, [n, i])
            require(result["sum"] == n+i and result["sequence"] == i+1, "parallel result")
    usage = client.usage(box)
    require(usage["final"] and not usage["held_u"], "hold")
    return dict(create_ready_us=ready-start, task_us=us()-start, vmm_cpu_us=usage["cpu_us"],
                spent_u=usage["spent_u"], peak_kib=max(x["peak_kib"] for x in client.samples(box)["items"]))


def measure(assets, mode, count):
    paths = ["control/microvm.py", "lab/cell.py", "lab/guest.c", "clients/vander.py",
             "engineering/v4/bench.py", "engineering/v6/bench.py"]
    rows = []
    parallel = mode == "parallel"
    report = dict(start=datetime.now(timezone.utc).isoformat(), mode=mode, requested=count,
                  kernel=platform.release(), python=platform.python_version(),
                  cpus=len(os.sched_getaffinity(0)), samples=rows,
                  source={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths})
    start = us()
    with tempfile.TemporaryDirectory() as tmp, closing(Service(
            Path(tmp)/"bench.db", uid(), assets=assets, mode="firecracker-dev",
            limits=Limits(2,2))) as service, Server(service, 0) as server:
        template = service.template
        report.update(startup_us=us()-start, template_us=template.prepare_us,
                      build_us=template.build_us, initrd_sha256=template.initrd_sha256,
                      sealed_bytes=sum(os.fstat(fd).st_size for fd in template.fds))
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            admin = Client(service.owner, url)
            key = admin.issue("demo", "demo-task", ttl_s=900)
            client = (Ready if mode=="warm" else SDK)(key["token"], url)
            client.http = []
            require(client.system()["mode"]=="firecracker-dev", "mode")
            start = us()
            pacing = 0
            with patch.object(service, "template", assets if mode=="unprepared" else template):
                for index in range(count):
                    limit = 240 if parallel else 450
                    with server.lock:
                        delay = (server.times[-limit]+60.1-time.monotonic()
                                 if len(server.times)>=limit else 0)
                    if delay > 0:
                        before = us()
                        time.sleep(delay)
                        pacing += us()-before
                    try:
                        if parallel:
                            barrier = threading.Barrier(2)
                            with ThreadPoolExecutor(2) as pool:
                                pending = [pool.submit(concurrent, Client(key["token"],url),barrier,n)
                                           for n in (1,2)]
                                pair = [f.result() for f in pending]
                            rows.extend(pair)
                        else:
                            before = us()
                            if mode=="warm":
                                client.prepare()
                            elif mode=="staged":
                                service.pre_stage()
                                require(service.staged is not None, "staging")
                                staged_scope = service.staged[0].bind()
                            prep = us()-before
                            row = trial(service, client)
                            if mode=="warm":
                                row.pop("boot_to_ping_us")
                                row.update(prefetch_us=prep, full_ready_us=prep+row["create_ready_us"])
                            else:
                                row["boot_to_ping_us"] -= row.get("boot_copy_us",0)+row.get("boot_artifact_verify_us",0)
                                if mode=="staged":
                                    with service.tx() as db:
                                        require(db.execute("SELECT 1 FROM vm_sessions WHERE scope=?",
                                                           (staged_scope,)).fetchone(), "unexpected fallback")
                                    row.update(pre_stage_us=prep, full_ready_us=prep+row["create_ready_us"])
                            rows.append(row)
                    except Exception as exc:
                        report["failure"] = type(exc).__name__
                        import traceback
                        traceback.print_exc()
                        break
                    print(mode, index+1, rows[-1]["create_ready_us"], file=sys.stderr, flush=True)
            elapsed = us()-start
            report.update(summary=stats(rows), wall_us=elapsed, pacing_us=pacing,
                          tasks_per_min=round(60e6*len(rows)/elapsed,3), failures=int("failure" in report))
            admin.revoke(key["id"])
        finally:
            server.shutdown()
            thread.join()
    for name, who in (("controller_sdk",resource.RUSAGE_SELF),("children",resource.RUSAGE_CHILDREN)):
        r = resource.getrusage(who)
        report[name] = dict(peak_rss_kib=r.ru_maxrss, cpu_s=r.ru_utime+r.ru_stime,
                            input_blocks=r.ru_inblock, output_blocks=r.ru_oublock)
    return report


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser()
    cli.add_argument("assets", type=Path)
    cli.add_argument("mode", choices=("unprepared","prepared","staged","warm","parallel"))
    cli.add_argument("count", type=int, choices=range(1,51))
    args = cli.parse_args()
    result = measure(args.assets.resolve(strict=True),args.mode,args.count)
    print(json.dumps(result, indent=2))
    sys.exit(result["failures"])
