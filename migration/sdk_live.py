"""Bounded lockstep SDK experiment. No listening provider endpoint."""
import argparse
from contextlib import closing, contextmanager, ExitStack
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
from threading import Thread, Timer

from clients.vander import APIError, Client
from control.__main__ import Server
from control.service import Service
from control.store import uid
from .sdk_check import DAYTONA, E2B, isolated_command

SPEC = dict(task="demo-task", ttl_s=600, budget_u=5000)
VM_SPEC = dict(SPEC, template="summary-v1", ttl_s=45)


def check(condition):
    if not condition:
        raise AssertionError("Lifecycle invariant failed")


@contextmanager
def lab(mode="simulation", *, assets=None):
    with tempfile.TemporaryDirectory() as temp, ExitStack() as cleanup:
        if assets is None:
            service = Service(Path(temp)/"lab", uid(), mode=mode)
        else:
            from control.microvm import MicroVM
            from control.policy import Limits
            service = MicroVM(Path(temp)/"lab", uid(), mode="firecracker-dev",
                              limits=Limits(workers=2), assets=assets)
            cleanup.callback(service.close)
        with Server(service) as server:
            # No runner. Leave the separate queued cancel probe unclaimed.
            thread = Thread(target=ThreadingHTTPServer.serve_forever, args=(server, .05))
            thread.start()
            try:
                origin = "http://127.0.0.1:" + str(server.server_port)
                owner = Client(service.owner, origin)
                key = owner.issue("demo", SPEC["task"], scopes=["read","run","files","stop","fork"])
                yield Client(key["token"], origin), owner, key["id"]
            finally:
                server.shutdown()
                thread.join()


def cancellation():
    with lab("linux-dev") as (client, owner, key_id):
        with client.sandbox(**SPEC) as box:
            op = client.start(box, ["pwd"])
            check(op["status"] == "pending")
            key = uid()
            cancelled = client.cancel(op["id"], key)
            check(cancelled["error"] == "CANCELLED")
            check(cancelled == client.cancel(op["id"], key))
            check(list(client.events(op["id"]))[-1]["channel"] == "cancelled")
        check(client.usage(box)["final"] and not client.usage(box)["held_u"])
        owner.revoke(key_id)


def data_plane(client, box):
    client.write(box, "sample", "stream")
    check(client.read(box, "sample") == "stream")
    op = client.start(box, ["cat", "sample"])
    frames = list(client.events(op["id"]))
    check(frames[0]["channel"] == "stdout" and frames[0]["data"] == "stream")
    check(frames[-1]["channel"] == "exit" and frames[-1]["exit_code"] == 0)
    check(list(client.events(op["id"], after=1)) == frames[1:])
    check(list(client.run(box, ["cat", "missing"]))[-1]["exit_code"] == 1)


def guest_result(client, box, values=None, sequence=1):
    argv = ["last-result"]
    if values is not None:
        payload = json.dumps(values)
        client.write(box, "data.json", payload)
        check(client.read(box, "data.json") == payload)
        argv = ["json-summary", "data.json"]
    op = client.start(box, argv, timeout_s=3)
    frames = list(client.events(op["id"]))
    client.wait(op)
    check(frames[-1]["channel"] == "exit" and frames[-1]["exit_code"] == 0)
    check(all(frame["channel"] == "stdout" for frame in frames[:-1]))
    check(list(client.events(op["id"], after=1)) == frames[1:])
    result = json.loads("".join(frame["data"] for frame in frames[:-1]))
    if values is not None:
        check(result == dict(count=len(values), min=min(values), max=max(values),
                             sum=sum(values), sequence=sequence))
    return result


def envelope(e2b, box):
    if e2b:
        return 201, dict(templateID="python-v1", sandboxID=box, clientID="synthetic",
                         envdVersion="0.0.0")
    return 200, dict(id=box, organizationId="demo", name=box, user="fixture", env={},
                     labels={}, public=False, networkBlockAll=True, target="offline",
                     cpu=1, gpu=0, memory=1, disk=1, toolboxProxyUrl="https://fixture.invalid")


def guest_wire(client, box, e2b, expect, reply):
    root = "" if e2b else "/toolbox/"+box+"/toolbox"
    files = root+"/files"
    session = root+"/process/session"
    start = "/process.Process/Start"
    payload = "[-3, 4, 7]"
    expect(["POST", (files if e2b else files+"/upload")+"?path=data.json", payload])
    rev, key = client.inspect(box)["revision"], uid()
    upload = client.write(box,"data.json",payload,key,rev)
    check(client.write(box,"data.json",payload,key,rev) == upload)
    reply(200,[{"path":"data.json","name":"data.json","type":"file"}] if e2b else None)
    expect(["GET",(files if e2b else files+"/download")+"?path=data.json",None])
    downloaded = client.read(box,"data.json")
    check(downloaded == payload)
    reply(200,downloaded)

    expect(["POST", start, dict(process=dict(cmd="json-summary",args=["data.json"]))] if e2b else
           ["POST", root+"/process/execute", dict(command="json-summary data.json")])
    rev, key = client.inspect(box)["revision"], uid()
    job = client.start(box,["json-summary","data.json"],3,key,rev)
    check(client.start(box,["json-summary","data.json"],3,key,rev) == job)
    frames = list(client.events(job["id"]))
    client.wait(job)
    check(len(frames) == 2 and frames[0]["channel"] == "stdout"
          and frames[1]["channel"] == "exit" and frames[1]["exit_code"] == 0)
    result = json.loads(frames[0]["data"])
    check(result == dict(sum=8,count=3,min=-3,max=7,sequence=1))
    if e2b:
        reply(200,dict(pid=1,chunks=1))
        reply(200,frames[0]["data"])
        reply(200,json.dumps(dict(exitCode=0,exited=True,status="exited")))
        expect(["POST",start,dict(process=dict(cmd="pty-demo",args=["live"]))])
    else:
        reply(200,dict(result=frames[0]["data"],exitCode=0))
        expect(["POST",session,dict(sessionId="demo")])
        reply(200,None)
        expect(["POST",session+"/demo/exec",dict(command="pty-demo live",runAsync=True)])

    live = client.start(box,["pty-demo","live"],3)
    oid = live["id"]
    if e2b:
        reply(200,dict(pid=2,chunks=2))
    else:
        reply(200,dict(cmdId=oid))
        expect(["GET",session+"/demo/command/"+oid+"/logs?follow=true",None])
        reply(200,None)
    with closing(client.events(oid)) as stream:
        first = next(stream)
        check(first["data"] == "tty ready\n" and client.poll(oid)["status"] == "pending")
        reply(200,first["data"])
        client.terminal(oid,input="sum")
        second = next(stream)
        check(second["data"] == "21\n" and client.poll(oid)["status"] == "pending")
        reply(200,second["data"])
        expect(["POST","/process.Process/SendSignal",dict(process=dict(pid=2),signal="SIGNAL_SIGKILL")]
               if e2b else ["DELETE",session+"/demo",None])
        check(client.poll(oid)["status"] == "pending")
        key = uid()
        cancelled = client.cancel(oid,key)
        check(client.cancel(oid,key) == cancelled)
        tail = list(stream)
        check(len(tail) == 1 and tail[0]["channel"] == "cancelled")
    check(client.poll(oid)["error"] == "CANCELLED" and list(client.events(oid,after=2)) == tail)
    reply(200,{} if e2b else None)
    reply(200,json.dumps(dict(exitCode=-1,exited=False,status="cancelled")) if e2b else "")
    return result


def require_call(line, profile, call):
    def unique(items):
        if len(dict(items)) != len(items):
            raise ValueError("Unexpected SDK request")
        return dict(items)
    expected = json.dumps([profile,call],sort_keys=True)
    if (not line or len(line)>4096 or
            json.dumps(json.loads(line,object_pairs_hook=unique),sort_keys=True) != expected):
        raise ValueError("Unexpected SDK request")


def journey(process, profile, assets=None, *, wire=False):
    guest = assets is not None
    spec = VM_SPEC if guest else SPEC
    e2b = profile == E2B
    create = json.loads(Path(__file__).with_name("sdk-wire.json").read_text())[profile]["lifecycle"][0]
    prefix = "/sandboxes/" if e2b else "/sandbox/"

    def expect(call):
        require_call(process.stdout.readline(4097),"e2b" if e2b else "daytona",call)

    def reply(status, body):
        process.stdin.write(json.dumps([status, body]) + "\n")
        process.stdin.flush()

    with lab(assets=assets) as (client, owner, key_id):
        if guest:
            info = client.system()
            check(info["mode"] == "firecracker-dev" and info["template"] == "summary-v1")
        key = uid()
        expect(create)
        op = client.create(**spec, key=key)
        box = client.wait(op)["resource"]
        reply(*envelope(e2b, box))
        expect(create)
        check(client.create(**spec, key=key) == op)
        reply(*envelope(e2b, box))
        if wire:
            check(guest)
            first = guest_wire(client,box,e2b,expect,reply)
            values = [-3, 4, 7]
            if not e2b:
                for action in ("stop","start"):
                    expect(["POST",prefix+box+"/"+action,None])
                    if action == "stop":
                        client.pause(box)
                        check(client.inspect(box)["state"] == "PAUSED")
                    else:
                        client.resume(box)
                        check(guest_result(client,box) == first)
                    reply(*envelope(False,box))
        elif guest:
            values = [-3, 4, 7]
            first = guest_result(client, box, values)
        else:
            data_plane(client, box)
        targets = [box]
        if e2b:
            expect(["POST", prefix + box + "/pause", dict(memory=False, requireHealthyGuest=False)])
            client.pause(box)
            check(client.inspect(box)["state"] == "PAUSED")
            reply(204, None)
            expect(["POST", prefix + box + "/resume", dict(memory=False, timeout=600)])
            client.resume(box)
            check(client.inspect(box)["state"] == "READY")
            if guest:
                check(guest_result(client, box) == first)
            else:
                check(client.read(box, "sample") == "stream")
            reply(*envelope(True, box))
            expect(["POST", prefix + box + "/fork", dict(count=1, timeout=600)])
            if guest:
                client.pause(box)  # Vander requires a paused source snapshot.
            child = client.fork(box, **spec)["resource"]
            targets.insert(0, child)
            if guest:
                check(client.inspect(box)["state"] == "PAUSED")
                check(client.read(child, "data.json") == json.dumps(values))
                check(guest_result(client, child) == first)
                guest_result(client, child, [80], sequence=2)
                client.resume(box)
                check(client.read(box, "data.json") == json.dumps(values))
                check(guest_result(client, box) == first)
            else:
                check(client.read(child, "sample") == "stream")
                client.write(child, "sample", "fork")
                check(client.read(box, "sample") == "stream")
            reply(201, [dict(sandbox=envelope(True, child)[1])])

        for target in targets:
            expect(["DELETE", prefix + target, None])
            client.stop(target)
            usage = client.usage(target)
            check(usage["final"] and not usage["held_u"])
            reply(*((204, None) if e2b else envelope(False, target)))
        boxes = client.request("GET", "/sandboxes")["items"]
        check(sorted(item["id"] for item in boxes) == sorted(targets))
        check(all(item["state"] == "TERMINATED" for item in boxes))
        check(client.receipt(SPEC["task"])["net_u"] == sum(client.usage(t)["spent_u"] for t in targets))
        owner.revoke(key_id)
        expect(create)
        try:
            client.create(**spec, key=uid())
        except APIError as error:
            check(error.status == 401 and error.code == "AUTH")
            reply(error.status, dict(code=error.status, message=error.code))
        else:
            raise AssertionError("Revoked token accepted")


def run(cache, assets=None, *, wire=False):
    if wire and assets is None:
        raise ValueError("--guest-wire requires trusted guest assets")
    cancellation()
    with isolated_command(cache) as (command, env):
        with subprocess.Popen(command + ["--guest-wire" if wire else "--live"], env=env, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            watchdog = Timer(120 if assets is not None else 60, process.kill)
            watchdog.start()
            try:
                for profile in (E2B, DAYTONA):
                    journey(process, profile, assets, wire=wire)
                process.stdin.close()
                check(process.stdout.read(1) == "" and process.wait() == 0)
            finally:
                watchdog.cancel()
                if process.poll() is None:
                    process.kill()
    mode = "firecracker-dev summary-v1 TTL 45s" if assets is not None else "simulation"
    print("PASS", E2B, DAYTONA, mode, "bridged lifecycle",
          "E2B envd wire, Daytona Toolbox, running PTY cancellation" if wire else "native data plane",
          "and separate linux-dev queued cancellation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--assets", type=Path, help="Run the trusted Firecracker summary-v1 guest")
    parser.add_argument("--guest-wire", action="store_true", help="Exercise bounded provider data requests")
    args = parser.parse_args()
    run(args.cache, args.assets, wire=args.guest_wire)
