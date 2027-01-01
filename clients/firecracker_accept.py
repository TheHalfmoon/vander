"""Run four serial, scoped developer journeys. --assets creates an isolated lab per client."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import select
import signal
import subprocess
import sys
import tempfile

from vander import Client, APIError


def verify_meter(result):
    """Reconstruct the lab tariff from monotonic VM sample intervals."""
    rows = result["samples"]
    phases = [r["phase"] for r in rows if r["phase"] != "sample"]
    if phases != ["boot","run","pause","resume","run","run","stop"]:
        raise ValueError("unexpected transitions")
    cpu = wall = storage = stored = ram = 0
    active = True
    for i, row in enumerate(rows, 1):
        elapsed = row["wall_us"] - wall
        if row["id"] != str(i) or row["cpu_us"] < cpu or not 0 < elapsed <= 15000000:
            raise ValueError("invalid VM sample")
        ram += elapsed * 256 * active
        storage += elapsed * stored
        active = row["pids"] > 0
        stored = (row["stored_bytes"] + 1048575) // 1048576
        if row["phase"] == "pause" and (active or not stored):
            raise ValueError("pause did not release VMM")
        if row["phase"] == "resume" and (not active or stored):
            raise ValueError("restore did not replace snapshot")
        cpu,wall = row["cpu_us"],row["wall_us"]
    gross, residual = divmod(cpu*1024*25000 + ram*8000 + storage*150, 3600000000*1024)
    usage = result["usage"]
    period, = result["attempt"]["periods"]
    for key,value in dict(cpu_us=cpu,ram_mib_us=ram,stored_mib_us=storage).items():
        if usage[key] != value or period[key] != value:
            raise ValueError("resource total mismatch")
    if (active or stored or usage["spent_u"] != gross or usage["measured_u"] != gross
            or period["gross_u"] != gross or period["residual"] != residual or period["refund_u"]):
        raise ValueError("receipt mismatch")


@contextmanager
def environment(root, assets):
    env = {k: os.environ[k] for k in ("PATH","SYSTEMROOT") if k in os.environ}
    if not assets:
        yield dict(env, VANDER_URL=os.environ["VANDER_URL"], VANDER_KEY=os.environ["VANDER_KEY"])
        return
    owner = secrets.token_hex(32)
    with tempfile.TemporaryDirectory(prefix="vander-accept-") as tmp:
        server_env = dict(env,VANDER_OWNER=owner)
        for name in ("HOME","USER","XDG_RUNTIME_DIR","DBUS_SESSION_BUS_ADDRESS","LANG"):
            if name in os.environ:
                server_env[name] = os.environ[name]
        cmd = [sys.executable,"-B","-u","-m","control","--backend","firecracker-dev",
               "--assets",str(assets),"--db",str(Path(tmp)/"test.sqlite"),"--port","0"]
        with subprocess.Popen(cmd,cwd=root.parent,env=server_env,stdout=subprocess.PIPE,text=True) as server:
            try:
                if not select.select([server.stdout],[],[],15)[0]:
                    raise RuntimeError("Firecracker service startup timed out")
                ready = re.fullmatch(r"Vander firecracker-dev listening on (http://127\.0\.0\.1:\d+)",
                                     server.stdout.readline(256).strip())
                if not ready:
                    raise RuntimeError("Firecracker service did not start")
                url = ready[1]
                admin = Client(owner,url)
                key = admin.issue("demo","demo-task",ttl_s=180)
                try:
                    yield dict(env,VANDER_URL=url,VANDER_KEY=key["token"])
                finally:
                    admin.revoke(key["id"])
                try:
                    Client(key["token"],url).system()
                except APIError as error:
                    if error.status not in (401,403):
                        raise
                else:
                    raise RuntimeError("Revoked key still works")
            finally:
                if server.poll() is None:
                    server.send_signal(signal.SIGINT)
                try:
                    code = server.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
                    raise
                if code:
                    raise RuntimeError("Service did not stop cleanly")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets",type=Path,help="Start fresh loopback services using verified guest assets")
    args = parser.parse_args()
    assets = args.assets.resolve(strict=True) if args.assets else None
    root = Path(__file__).resolve().parent
    if not assets and (not os.getenv("VANDER_URL") or not os.getenv("VANDER_KEY")):
        raise SystemExit("Set a loopback VANDER_URL and dedicated task VANDER_KEY")
    python = [sys.executable,"-B"]
    commands = {"python": python+["firecracker.py"], "typescript": ["node","firecracker.ts"],
                "cli": python+["vander.py","firecracker"], "mcp": python+["firecracker.py","--mcp"]}
    seen = set()
    for name, command in commands.items():
        with environment(root, assets) as env:
            response = subprocess.run(command, cwd=root, env=env, stdout=subprocess.PIPE,
                                      text=True, check=True, timeout=90)
        result = json.loads(response.stdout)
        verify_meter(result)
        if (result["box"] in seen or result["attempt"]["sandbox"] != result["box"] or
                result["first"] != result["restored"] or result["second"]["sequence"] != 2):
            raise RuntimeError("Guest journey mismatch")
        seen.add(result["box"])
        print(json.dumps(dict(client=name, **result)), flush=True)


if __name__ == "__main__":
    main()
