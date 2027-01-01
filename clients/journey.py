"""W09 isolated HTTP journeys. Run via go test ./clients -run TestJourney."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

from vander import Client, APIError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from control.__main__ import Server
from control.service import Service
from control.store import uid, Problem

STEPS = json.loads((ROOT/"docs/vander/journey.json").read_text("utf8"))
CONFIG = json.loads((ROOT/"clients/testdata/journey.json").read_text("utf8"))
PYTHON = [sys.executable, "-B"]
CLI = PYTHON + ["clients/vander.py"]


class Fixture(Service):
    fault = "exit"

    def read(self, db, path, task, scopes, q, actor=None):
        result = super().read(db, path, task, scopes, q, actor=actor)
        mutation = os.getenv("VANDER_JOURNEY_MUTATION")
        if mutation == "charge" and path.endswith("/usage") and result["final"]:
            result["spent_u"] += 1
        if mutation == "revision" and isinstance(result, dict) and result.get("state") == "PAUSED":
            result["revision"] += 1
        if path.endswith("/events") and result and result[0]["data"]=="ok\n":
            if self.fault == "expired":
                raise Problem(410, "GONE")
            if self.fault == "timeout":
                return [dict(seq=1,channel="timeout",data="",exit_code=None)]
            if os.getenv("VANDER_JOURNEY_MUTATION")=="echo":
                result[0]["data"]="wrong\n"
        return result


class JourneyClient(Client):
    def stop(self, box, key=None):
        key = key or uid()
        first = super().stop(box, key)
        assert first == dict(STEPS[14][2], id=first["id"], resource=box)
        before = self.receipt("demo-task")
        replay = super().stop(box, key)
        assert replay == dict(STEPS[15][2], id=first["id"], resource=box)
        assert self.receipt("demo-task") == before, "duplicate termination changed receipt"
        return first


def python_case(c, mode):
    start = time.monotonic()
    elapsed = 0
    outcome = ""
    file = STEPS[4][1]
    try:
        with c.sandbox(**STEPS[1][1]) as box:
            state = c.inspect(box)
            assert state == dict(STEPS[3][2], id=box)
            revision = state["revision"]
            key = uid()

            def write():
                return c.write(box, **file, key=key, revision=revision)
            original = write()
            assert c.read(box,file["path"]) == file["text"]
            c.wait(c.start(box, **STEPS[5][1]))
            op = c.start(box, **STEPS[6][1])
            events = []
            for frame in c.events(op["id"]):
                if not events and frame["channel"] == "stdout":
                    elapsed = (time.monotonic()-start)*1000
                events.append(frame)
            if mode=="timeout":
                assert events[-1]["channel"]=="timeout"
                raise TimeoutError("injected timeout")
            assert events == [s[2] for s in STEPS[7:9]], "echo parity"
            assert list(c.events(op["id"],1)) == events[1:]
            assert c.usage(box) == CONFIG["activeUsage"]
            for action, index in ((c.pause,10),(c.resume,12)):
                change = action(box)
                assert change == dict(STEPS[index][2], id=change["id"], resource=box)
                assert c.inspect(box) == dict(STEPS[index+1][2], id=box), "revision parity"
            assert write()["id"] == original["id"]
            outcome = "exit"
    except APIError as exc:
        assert mode=="expired" and exc.status==410 and exc.code=="GONE"
        outcome = mode
    except TimeoutError as exc:
        assert mode=="timeout" and str(exc)=="injected timeout"
        outcome = mode
    return dict(box=box,outcome=outcome,elapsed=elapsed)


def child(cmd, env, stdin=None):
    result = subprocess.run(cmd,cwd=ROOT,env=env,input=stdin,text=True,
                            stdout=subprocess.PIPE,check=True,timeout=25)
    return result.stdout


def scoped_checks(c,env):
    with c.sandbox(**STEPS[1][1]) as box:
        revision = c.inspect(box)["revision"]
        cmd = CLI + ["start","--key",uid(),"--revision",str(revision),box,"pwd"]
        operation = json.loads(child(cmd,env))
        c.pause(box)
        c.resume(box)
        assert json.loads(child(cmd,env))["id"]==operation["id"]
        with c.sandbox(**STEPS[1][1]) as foreign:
            other = c.start(foreign,["pwd"])
            calls = [dict(jsonrpc="2.0",id=0,method="initialize")]
            for i,op in enumerate([operation,other],1):
                args = dict(operation=op["id"],after=0)
                calls.append(dict(jsonrpc="2.0",id=i,method="tools/call",params=dict(
                    name="events",arguments=args,_meta={"progressToken":i})))
            payload = "".join(json.dumps(x)+"\n" for x in calls)
            replies = [json.loads(x) for x in child(PYTHON+["clients/mcp_stdio.py"],
                       dict(env,VANDER_BOX=box),payload).splitlines()]
            assert replies[0]["result"]["protocolVersion"]=="2025-06-18"
            assert [(r["params"]["progressToken"],r["params"]["progress"])
                    for r in replies if r.get("method")=="notifications/progress"]==[(1,1),(1,2)]
            assert json.loads(replies[-2]["result"]["content"][0]["text"])[-1]["exit_code"]==0
            assert replies[-1]["result"]["isError"] is True
    assert c.receipt("demo-task")["attempts"]
    return ["cli-replay","mcp-progress","mcp-deny"]


def run():
    if not __debug__:
        raise RuntimeError("assertions required")
    with tempfile.TemporaryDirectory() as tmp:
        service = Fixture(Path(tmp)/"test.db",uid(),clock=lambda:1800000000)
        with Server(service) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                admin = Client(service.owner,url)
                key = admin.issue(**STEPS[0][1])
                try:
                    env = dict(os.environ,VANDER_KEY=key["token"],VANDER_URL=url)
                    env.pop("VANDER_OWNER",None)
                    c = Client(key["token"],url)
                    rows = []
                    for mode in CONFIG["cases"]:
                        service.fault = mode
                        for language in ("python","typescript"):
                            result = (python_case(JourneyClient(key["token"],url),mode) if language=="python" else
                                      json.loads(child(["node","--experimental-strip-types",
                                                        "clients/journey.ts",mode],env)))
                            box = result.pop("box")
                            assert result["outcome"]==mode
                            usage = c.usage(box)
                            assert usage == CONFIG["finalUsage"], "charge parity"
                            assert c.inspect(box) == dict(id=box,state="TERMINATED",
                                                         revision=CONFIG["terminalRevision"][mode])
                            receipt = c.receipt("demo-task")
                            periods, = [a["periods"] for a in receipt["attempts"] if a["sandbox"]==box]
                            period, = periods
                            assert period["gross_u"] == usage["spent_u"] and period["refund_u"]==0
                            assert all(period[k]==usage[k] for k in ("cpu_us","ram_mib_us","stored_mib_us"))
                            assert receipt["net_u"] == (len(rows)+1)*usage["spent_u"]
                            rows.append(dict(language=language,**result))
                    service.fault = "exit"
                    print(json.dumps(dict(rows=rows,checks=scoped_checks(c,env))))
                finally:
                    admin.revoke(key["id"])
            finally:
                server.shutdown()
                thread.join()


if __name__=="__main__":
    run()
