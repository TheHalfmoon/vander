"""Use one disposable live PTY through four clients. Node 24 required on PATH."""
import argparse
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from clients.vander import APIError, Client
from control.__main__ import Server
from control.service import Service
from control.policy import Limits
from control.store import uid


def check(server, guest):
    url = f"http://127.0.0.1:{server.server_port}"
    admin = Client(server.service.owner,url)
    issued = admin.issue("demo","demo-task")
    c = Client(issued["token"],url)
    with c.sandbox(task="demo-task",budget_u=2000, ttl_s=45, template="summary-v1" if guest else "python-v1") as box:
        env = dict(os.environ,VANDER_URL=url,VANDER_KEY=c._key,VANDER_BOX=box,VANDER_ENABLE_TERMINAL="1")
        def run(command, data=None):
            return subprocess.check_output(command,input=data,env=env,cwd=ROOT,text=True,timeout=15)

        def mcp(name, denied=False, **args):
            req = dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name=name,arguments=args))
            response = json.loads(run([sys.executable,"-B","clients/mcp_stdio.py"],json.dumps(req)+"\n"))["result"]
            assert bool(response.get("isError")) == denied, response
            return json.loads(response["content"][0]["text"])

        def cli(*args):
            return json.loads(run([sys.executable,"-B","clients/vander.py",*args]))

        op = mcp("start",command="pty-demo")["id"]
        env["OP"] = op
        first = cli("events",op,"--limit","1")
        assert first["seq"] == 1 and first["data"] == "tty ready\n", first
        ack = c.terminal(op,rows=24,cols=80,key="resize-1")
        assert ack == cli("terminal",op,"--rows","24","--cols","80","--key","resize-1")
        script = """
import {Client} from './clients/vander.ts'
const c = new Client(process.env.VANDER_KEY,process.env.VANDER_URL)
const ack = await c.terminal(process.env.OP,{input:'sum'},'sum-1')
for await (const f of c.events(process.env.OP,1)){
  if (f.data==='21\\n'){console.log(JSON.stringify([ack,f.seq]));break}
}
"""
        sent, cursor = json.loads(run(["node","--input-type=module","-e",script]))
        assert sent == dict(id=op,seq=2)
        assert mcp("terminal",operation=op,input="count")["seq"] == 3
        assert cli("terminal",op,"--input","quit")["seq"] == 4
        tail = mcp("events",operation=op,after=cursor)
        all_frames = list(c.events(op))
        assert tail == all_frames[cursor:] and tail[-1]["exit_code"] == 0
        assert [f["seq"] for f in all_frames] == list(range(1,len(all_frames)+1))
        for expected in ("size 24x80\n","21\n","3\n","bye\n" if guest else "closed\n"):
            assert expected in [f["data"] for f in all_frames]
        print("4 clients, 4 accepted inputs, 1 exact retry,",len(all_frames),"ordered frames")
        for reason in ("cancelled", "timeout"):
            oid = c.start(box,["pty-demo","live"],1 if reason=="timeout" else 8)["id"]
            assert cli("events",oid,"--limit","1")["data"]=="tty ready\n"
            if reason=="cancelled":
                mcp("cancel",operation=oid)
            last = mcp("events",operation=oid,after=1)[-1]
            assert last["channel"]==reason, last
            assert list(c.events(oid))[-1] == last
            proc = subprocess.run([sys.executable,"-B","clients/vander.py","events",oid],
                capture_output=True,text=True,timeout=10,cwd=ROOT,env=env)
            assert proc.returncode == (124 if reason=="timeout" else 130)
            assert json.loads(proc.stdout.splitlines()[-1]) == last
            env["CHECK"] = oid
            script = """
import {Client} from './clients/vander.ts'
const c = new Client(process.env.VANDER_KEY,process.env.VANDER_URL)
let last
for await (const f of c.events(process.env.CHECK)) last=f
console.log(JSON.stringify(last))
"""
            assert json.loads(run(["node","--input-type=module","-e",script])) == last
            if reason=="timeout":
                assert last["exit_code"]==124
    assert c.usage(box)["held_u"] == 0

    assert [a["sandbox"] for a in c.receipt("demo-task")["attempts"]] == [box]

    def denied_events(status):
        try:
            list(c.events(op))
        except APIError as error:
            assert error.status == status, error.status
        else:
            raise AssertionError("unexpected replay")
        assert mcp("events",denied=True,operation=op,after=0)["status"] == status
        proc = subprocess.run([sys.executable,"-B","clients/vander.py","events",op],
            capture_output=True,text=True,timeout=10,cwd=ROOT,env=env)
        assert proc.returncode==1 and not proc.stdout and json.loads(proc.stderr)["status"]==status
        script = """
import {Client} from './clients/vander.ts'
const c = new Client(process.env.VANDER_KEY,process.env.VANDER_URL)
try { await c.events(process.env.OP).next() }
catch(e){ console.log(e.status) }
"""
        assert int(run(["node","--input-type=module","-e",script])) == status
    denied_events(410)
    admin.revoke(issued["id"])
    denied_events(401)
    print("cancel, timeout, zero holds, four-client 410 and 401 passed")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets",type=Path)
    assets = parser.parse_args().assets
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        db = Path(tmp)/"cell"
        if assets:
            from control.microvm import MicroVM
            service = stack.enter_context(closing(MicroVM(db,uid(),mode="firecracker-dev",
                assets=str(assets.resolve(strict=True)),limits=Limits(seconds=10))))
        else:
            service = Service(db,uid(),mode="linux-dev",limits=Limits(seconds=30))
        with Server(service,0) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                check(server, bool(assets))
            finally:
                server.shutdown()
                thread.join()
