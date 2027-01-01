"""Local operator CLI and SDK. MCP exposes only a bounded read-only run."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from builds import catalog
from builds.catalog_release import PUBLIC, SIGNATURE


class GuestCatalog:
    def __init__(self, assets, database):
        self.assets = Path(assets).resolve(strict=True)
        self.database = Path(database).absolute()

    def change(self, action, runtime, version=None):
        if action not in ("install","upgrade","rollback") or runtime not in ("node","python3"):
            raise ValueError("unsupported operation")
        if action == "rollback" and version is not None:
            raise ValueError("rollback takes no version")
        store = catalog.Catalog(self.database,PUBLIC,catalog.manifest(),SIGNATURE)
        try:
            if action == "rollback":
                return store.rollback(runtime)
            name,_ = catalog._package(runtime,version)
            return getattr(store,action)(runtime,version,name)
        finally:
            store.close()

    def run(self):
        if not self.database.is_file():
            raise PermissionError("missing catalog")
        result = subprocess.run(["systemd-run","--quiet","--user","--scope","-p","Delegate=yes",
            "-p","RuntimeMaxSec=60s","-p","TimeoutStopSec=2s",sys.executable,"-B","-m",
            "lab.node_guest",str(self.assets),str(self.database)],check=True,timeout=70,
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            cwd=Path(__file__).resolve().parents[1])
        return json.loads(result.stdout)


def serve(client):
    ready = False
    remaining = 3
    while raw := sys.stdin.buffer.readline(8193):
        if len(raw)>8192:
            raise SystemExit("frame limit")
        reply = dict(jsonrpc="2.0",id=None)
        try:
            request = json.loads(raw)
            if type(request) is not dict or request.get("jsonrpc")!="2.0":
                raise ValueError()
            if "id" not in request:
                continue
            if type(request["id"]) not in (int,str):
                raise ValueError()
            reply["id"] = request["id"]
            method = request["method"]
            if method == "initialize":
                ready = True
                value = dict(protocolVersion="2025-06-18",capabilities={"tools":{}},
                             serverInfo=dict(name="vander-offline-catalog",version="1"))
            elif method == "ping":
                value = {}
            elif ready and method == "tools/list":
                value = dict(tools=[dict(name="catalog_score",description="Run installed synthetic Node and Python scores in a disposable VM",
                    inputSchema=dict(type="object",properties={},additionalProperties=False))])
            elif ready and method == "tools/call":
                params = request["params"]
                if (type(params) is not dict or params.get("name")!="catalog_score"
                        or params.get("arguments",{})!={} or not remaining):
                    raise ValueError()
                remaining -= 1
                try:
                    value = dict(content=[dict(type="text",text=json.dumps(client.run()))])
                except (OSError,subprocess.SubprocessError,ValueError):
                    value = dict(isError=True,content=[dict(type="text",text="Guest run refused")])
            else:
                raise ValueError()
            reply["result"] = value
        except (KeyError,ValueError,TypeError,RecursionError):
            reply["error"] = dict(code=-32600,message="Invalid or unavailable request")
        print(json.dumps(reply),flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("action",choices=("install","upgrade","rollback","run","mcp"))
    parser.add_argument("runtime",nargs="?",choices=("node","python3"))
    parser.add_argument("version",nargs="?",type=int)
    args = parser.parse_args()
    if os.getuid()==0:
        parser.error("ordinary user required")
    client = GuestCatalog(os.environ["VANDER_CELL_ASSETS"],args.database)
    if args.action in ("mcp","run") and args.runtime:
        parser.error("run takes no runtime")
    if args.action=="mcp":
        serve(client)
    else:
        print(json.dumps(client.run() if args.action=="run" else
                         client.change(args.action,args.runtime,args.version)))


if __name__ == "__main__":
    main()
