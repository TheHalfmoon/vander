"""Bounded lockstep SDK experiment. No listening provider endpoint."""
import argparse
from contextlib import contextmanager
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


def check(condition):
    if not condition:
        raise AssertionError("Lifecycle invariant failed")


@contextmanager
def lab(mode="simulation"):
    with tempfile.TemporaryDirectory() as temp:
        service = Service(Path(temp)/"lab", uid(), mode=mode)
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


def envelope(e2b, box):
    if e2b:
        return 201, dict(templateID="python-v1", sandboxID=box, clientID="synthetic",
                         envdVersion="0.0.0")
    return 200, dict(id=box, organizationId="demo", name=box, user="fixture", env={},
                     labels={}, public=False, networkBlockAll=True, target="offline",
                     cpu=1, gpu=0, memory=1, disk=1, toolboxProxyUrl="https://fixture.invalid")


def journey(process, profile):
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

    with lab() as (client, owner, key_id):
        key = uid()
        expect(create)
        op = client.create(**SPEC, key=key)
        box = client.wait(op)["resource"]
        reply(*envelope(e2b, box))
        expect(create)
        check(client.create(**SPEC, key=key) == op)
        reply(*envelope(e2b, box))
        data_plane(client, box)
        targets = [box]
        if e2b:
            expect(["POST", prefix + box + "/pause", dict(memory=False, requireHealthyGuest=False)])
            client.pause(box)
            check(client.inspect(box)["state"] == "PAUSED")
            reply(204, None)
            expect(["POST", prefix + box + "/resume", dict(memory=False, timeout=600)])
            client.resume(box)
            check(client.inspect(box)["state"] == "READY" and client.read(box, "sample") == "stream")
            reply(*envelope(True, box))
            expect(["POST", prefix + box + "/fork", dict(count=1, timeout=600)])
            child = client.fork(box, **SPEC)["resource"]
            targets.insert(0, child)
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
            client.create(**SPEC, key=uid())
        except APIError as error:
            check(error.status == 401 and error.code == "AUTH")
            reply(error.status, dict(code=error.status, message=error.code))
        else:
            raise AssertionError("Revoked token accepted")


def run(cache):
    cancellation()
    with isolated_command(cache) as (command, env):
        with subprocess.Popen(command + ["--live"], env=env, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            watchdog = Timer(60, process.kill)
            watchdog.start()
            try:
                for profile in (E2B, DAYTONA):
                    journey(process, profile)
                process.stdin.close()
                check(process.stdout.read(1) == "" and process.wait() == 0)
            finally:
                watchdog.cancel()
                if process.poll() is None:
                    process.kill()
    print("PASS", E2B, DAYTONA, "bridged lifecycle, native data plane and queued cancellation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    run(parser.parse_args().cache)
