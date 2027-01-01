"""One unprivileged loopback service, real trusted KVM guests, serial Python SDK."""
import argparse
from contextlib import contextmanager, closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import sqlite3
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/"clients"))
from control.__main__ import Server
from control import microvm
from control.store import uid
from firecracker import OPTIONS, FIRST, SECOND, expected
from firecracker_accept import verify_meter
from vander import Client


def us():
    return time.monotonic_ns() // 1000


def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def stats(rows):
    return {key: {f"p{p}": values[(len(rows)*p + 99)//100-1] for p in (50,95,99)}
            for key in rows[0] for values in [sorted(r[key] for r in rows)]} if rows else {}


class Service(microvm.MicroVM):
    """Instrument normal code paths without replacing requests or transactions."""
    def __init__(self, *args, **kwargs):
        self.calls = []
        self.db = []
        super().__init__(*args, **kwargs)

    def request(self, *args, **kwargs):
        start = us()
        try:
            return super().request(*args, **kwargs)
        finally:
            self.calls.append(us()-start)

    @contextmanager
    def transaction(self, init):
        start = us()
        with super().transaction(init) as db:
            opened = us()
            yield db
            leaving = us()
        self.db.append((opened-start, leaving-opened, us()-leaving))


class SDK(Client):
    @contextmanager
    def _open(self,*args,**kwargs):
        start = us()
        try:
            with super()._open(*args,**kwargs) as response:
                yield response
        finally:
            self.http.append(us()-start)


def trial(service, client):
    counters = {}
    commands = iter(("first","last","second"))
    def timed(name, fn, *args, **kwargs):
        start = us()
        result = fn(*args, **kwargs)
        counters[name+"_us"] = us()-start
        return result

    class Channel(microvm.Channel):
        def call(self, action, *args, **kwargs):
            name = next(commands) if action == "run" else action
            start = us()
            response = super().call(action, *args, **kwargs)
            if action != "sample":
                counters[name+"_rpc_us"] = us()-start
                for key,value in response["timing_us"].items():
                    counters[name+"_"+key+"_us"] = value
            return response

    def execute(name, argv):
        op = timed(name+"_submit",client.start,box,argv,5)
        timed(name+"_wait",client.wait,op)
        frames = timed(name+"_stream",list,client.events(op["id"]))
        require(frames[-1]["channel"]=="exit" and frames[-1]["exit_code"]==0,"guest exit")
        return json.loads("".join(f["data"] for f in frames if f["channel"]=="stdout"))

    service.calls.clear()
    service.db.clear()
    client.http = []
    start = us()
    sdk_start = time.thread_time_ns()
    process_start = time.process_time_ns()
    with patch.object(microvm, "Channel", Channel):
        op = timed("create_submit",client.create,**OPTIONS,key=uid())
        box = op["resource"]
        try:
            timed("create_wait",client.wait,op)
            counters["create_ready_us"] = us()-start
            timed("write",client.write,box,"data.json",json.dumps(FIRST))
            first = execute("first",["json-summary","data.json"])
            require(first==expected(FIRST,1),"first")
            counters["to_output_us"] = us()-start
            timed("pause",client.pause,box)
            timed("resume",client.resume,box)
            require(execute("last",["last-result"])==first,"restore")
            timed("rewrite",client.write,box,"data.json",json.dumps(SECOND))
            require(execute("second",["json-summary","data.json"])==expected(SECOND,2),"second")
        finally:
            timed("stop",client.stop,box)
    usage = timed("usage",client.usage,box)
    receipt = timed("receipt",client.receipt,OPTIONS["task"])
    counters["task_us"] = us()-start
    counters["client_thread_cpu_us"] = (time.thread_time_ns()-sdk_start)//1000
    counters["controller_and_client_cpu_us"] = (time.process_time_ns()-process_start)//1000
    counters["http_calls"] = len(client.http)
    counters["http_us"] = sum(client.http)
    counters["request_us"] = sum(service.calls)
    counters["sdk_transport_us"] = counters["http_us"]-counters["request_us"]
    counters["outside_http_us"] = counters["task_us"]-counters["http_us"]
    counters["transactions"] = len(service.db)
    for key,values in zip(("open_lock","transaction_body","commit_close"),zip(*service.db)):
        counters[key+"_us"] = sum(values)
    rows = client.samples(box)["items"]
    attempt, = [a for a in receipt["attempts"] if a["sandbox"]==box]
    verify_meter(dict(samples=rows,usage=usage,attempt=attempt))
    require(usage["final"] and usage["held_u"]==0 and usage["spent_u"]<=OPTIONS["budget_u"],"hold")
    counters.update(vmm_cpu_us=usage["cpu_us"],peak_kib=max(x["peak_kib"] for x in rows),
                    snapshot_bytes=max(x["stored_bytes"] for x in rows),spent_u=usage["spent_u"],
                    ram_mib_us=usage["ram_mib_us"],stored_mib_us=usage["stored_mib_us"])
    for phase in ("boot","resume"):
        counters[phase+"_to_ping_us"] = sum(v for k,v in counters.items() if
            k.startswith(phase+"_") and k not in (phase+"_rpc_us",phase+"_prepare_us",phase+"_us"))
    return counters


def run(assets, count):
    from control.policy import Limits
    rows = []
    files = ["lab/cell.py","lab/guest.c","lab/initrd.py","control/microvm.py",
             "clients/vander.py","engineering/v4/bench.py"]
    report = dict(requested=count,profile="firecracker-dev",concurrency=1,
                  start=datetime.now(timezone.utc).isoformat(),samples=rows,
                  python=platform.python_version(),kernel=platform.release(),
                  sqlite=sqlite3.sqlite_version,logical_cpus=len(os.sched_getaffinity(0)),
                  source_sha256={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in files})
    with tempfile.TemporaryDirectory() as tmp, closing(Service(
            Path(tmp)/"lab.db",uid(),assets=assets,mode="firecracker-dev",limits=Limits())) as service:
        with Server(service,0) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                admin = Client(service.owner,url)
                key = admin.issue("demo","demo-task",ttl_s=900)
                try:
                    client = SDK(key["token"],url)
                    client.http = []
                    require(client.system()["mode"]=="firecracker-dev","backend")
                    start = us()
                    pacing = 0
                    for index in range(count):
                        # Leave headroom for boot polling under the normal 600 requests/minute limit.
                        while True:
                            with server.lock:
                                if len(server.times)<490:
                                    break
                                delay = server.times[-490]+60.01-time.monotonic()
                            if delay<=0:
                                break
                            sleep_start = us()
                            time.sleep(delay)
                            pacing += us()-sleep_start
                        try:
                            rows.append(trial(service,client))
                        except Exception as exc:
                            report["failure"] = type(exc).__name__
                            break
                        print(index+1,rows[-1]["task_us"],file=sys.stderr,flush=True)
                    wall = us()-start
                    report.update(wall_us=wall,pacing_us=pacing,successes=len(rows),
                                  failures=int("failure" in report),summary=stats(rows),
                                  tasks_per_min=round(60e6*len(rows)/wall,3),
                                  combined_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
                finally:
                    admin.revoke(key["id"])
            finally:
                server.shutdown()
                thread.join()
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--assets",required=True,type=Path)
    parser.add_argument("--count",type=int,default=20,choices=range(1,101))
    args=parser.parse_args()
    os.umask(0o077)
    result=run(args.assets.resolve(strict=True),args.count)
    print(json.dumps(result,indent=2))
    sys.exit(result["failures"])
