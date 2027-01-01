"""Bounded lockstep SDK experiment. No listening provider endpoint."""
import argparse
from contextlib import contextmanager, ExitStack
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


def journey(process, profile, assets=None):
    guest = assets is not None
    spec = VM_SPEC if guest else SPEC
    e2b = profile == E2B
    create = json.loads(Path(__file__).with_name("sdk-wire.json").read_text())[profile]["lifecycle"][0]
    prefix = "/sandboxes/" if e2b else "/sandbox/"

    def expect(call):
        line = process.stdout.readline(4097)
        expected = ["e2b" if e2b else "daytona", call]
        if len(line) > 4096 or json.dumps(json.loads(line), sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError("Unexpected SDK request")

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
        if guest:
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


def run(cache, assets=None):
    cancellation()
    with isolated_command(cache) as (command, env):
        with subprocess.Popen(command + ["--live"], env=env, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            watchdog = Timer(120 if assets is not None else 60, process.kill)
            watchdog.start()
            try:
                for profile in (E2B, DAYTONA):
                    journey(process, profile, assets)
                process.stdin.close()
                check(process.stdout.read(1) == "" and process.wait() == 0)
            finally:
                watchdog.cancel()
                if process.poll() is None:
                    process.kill()
    mode = "firecracker-dev summary-v1 TTL 45s" if assets is not None else "simulation"
    print("PASS", E2B, DAYTONA, mode, "bridged lifecycle, native data plane and separate linux-dev queued cancellation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--assets", type=Path, help="Run the trusted Firecracker summary-v1 guest")
    args = parser.parse_args()
    run(args.cache, args.assets)
