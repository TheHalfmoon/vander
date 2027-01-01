"""Offline provider wire fixture. Only --fetch retrieves pinned public packages."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.request import urlopen
from threading import Thread

from clients.vander import APIError, Client
from control.__main__ import Server
from control.service import Service
from control.store import uid
from .adapter import replay, require, UnsupportedFeature


def stage(cache, *, fetch=False):
    for item in json.loads(Path(__file__).with_name("sdk-lock.json").read_text()):
        name = item["name"]
        if Path(name).name != name or not item["url"].startswith((
                "https://archive.ubuntu.com/ubuntu/pool/", "https://files.pythonhosted.org/packages/")):
            raise ValueError("Unexpected package entry")
        source = cache / name
        if not source.exists() and fetch:
            with urlopen(item["url"], timeout=30) as response:
                data = response.read(16*1024*1024)
        else:
            data = source.read_bytes()
        algorithm = "sha256" if name.endswith(".whl") else "sha512"
        if hashlib.new(algorithm, data).hexdigest() != item[algorithm]:
            raise ValueError("Package integrity failure: " + name)
        if fetch and not source.exists():
            with source.open("xb") as out:
                out.write(data)
        yield name, data


@contextmanager
def isolated_command(cache):
    with tempfile.TemporaryDirectory() as temp:
        for name, data in stage(cache):
            (Path(temp)/name).write_bytes(data)
        command = ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session",
                   "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
                   "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
                   "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--chdir", "/tmp",
                   "--ro-bind", temp, "/packages", "--ro-bind",
                   str(Path(__file__).with_name("sdk_capture.py").resolve()), "/capture.py",
                   "/usr/bin/prlimit", "--core=0", "--cpu=30", "--as=1073741824",
                   "/usr/bin/python3", "-I", "-S", "-B", "/capture.py",
                   str(os.stat("/proc/self/ns/net").st_ino)]
        yield command, {"PATH":"/usr/bin:/bin", "HOME":"/tmp", "LANG":"C"}


def capture(cache):
    with isolated_command(cache) as (command, env):
        output = subprocess.check_output(command, env=env, timeout=45)
    return json.loads(output)


E2B = "e2b-python@2.68.1"
DAYTONA = "daytona-api@v0.190.0"


def recipe(profile, calls, *, daytona_ttl=None):
    """Convert only the captured private create and explicit delete pair."""
    require(type(calls) is list and len(calls) == 2)
    create, delete = calls
    require(type(create) is list and len(create) == 3 and type(create[2]) is dict)
    body = create[2]
    if profile == E2B:
        require(create[:2] == ["POST", "/v2/sandboxes"])
        require(delete == ["DELETE", "/sandboxes/fixture-box", None])
        require(set(body) == {"templateID","timeout","autoPause","autoPauseMemory","allow_internet_access"})
        require(body["autoPause"] is False and body["autoPauseMemory"] is True)
        require(body["allow_internet_access"] is False and daytona_ttl is None)
        require(type(body["timeout"]) is int and 30 <= body["timeout"] <= 3600)
        require(body["templateID"] == "python-v1")
        return [dict(op="create", template=body["templateID"], timeout=body["timeout"]), dict(op="kill")]
    require(profile == DAYTONA and create[:2] == ["POST", "/sandbox"])
    require(delete == ["DELETE", "/sandbox/fixture-box", None])
    require(set(body) == {"snapshot","public","networkBlockAll"})
    require(body["public"] is False and body["networkBlockAll"] is True)
    require(body["snapshot"] == "python-v1" and type(daytona_ttl) is int and 30 <= daytona_ttl <= 3600)
    return [dict(op="create", snapshot=body["snapshot"], ttl_s=daytona_ttl), dict(op="delete")]


def verify(traces):
    # Compare every sanitized upstream request with a fixed, independently reviewed snapshot.
    expected = json.loads(Path(__file__).with_name("sdk-wire.json").read_text())
    if json.dumps(traces, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("Upstream request drift")
    for profile, trace in traces.items():
        ttl = 600 if profile == DAYTONA else None
        calls = trace["lifecycle"]
        try:
            recipe(profile, [calls[0], trace["unsupported"]], daytona_ttl=ttl)
        except UnsupportedFeature:
            pass
        else:
            raise AssertionError("Unexpected lifecycle mapping")
        accepted = recipe(profile, calls, daytona_ttl=ttl)
        with tempfile.TemporaryDirectory() as tmp:
            service = Service(Path(tmp)/"lab", uid())
            with Server(service) as server:
                worker = Thread(target=server.serve_forever)
                worker.start()
                try:
                    origin = "http://127.0.0.1:" + str(server.server_port)
                    owner = Client(service.owner, origin)
                    key = owner.issue("demo", "demo-task")
                    client = Client(key["token"], origin)
                    scope = dict(task="demo-task", budget_u=500, key=uid())
                    replay(client, profile, accepted, **scope)
                    boxes = client.request("GET", "/sandboxes")["items"]
                    if len(boxes) != 1 or boxes[0]["state"] != "TERMINATED":
                        raise AssertionError("Expected one terminated sandbox")
                    box = boxes[0]["id"]
                    usage = client.usage(box)
                    if not usage["final"] or usage["held_u"] or client.receipt("demo-task")["net_u"]:
                        raise AssertionError("Unexpected remaining hold or debit")
                    owner.revoke(key["id"])
                    try:
                        replay(client, profile, accepted, **dict(scope, key=uid()))
                    except APIError as error:
                        if error.status != 401 or error.code != "AUTH":
                            raise
                    else:
                        raise AssertionError("Revoked key accepted")
                    print(profile, "PASS create, delete, final receipt, unsupported action and HTTP 401")
                finally:
                    server.shutdown()
                    worker.join()



if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--fetch", action="store_true", help="only fetch and verify the pinned artifacts")
    args = parser.parse_args()
    if args.fetch:
        args.cache.mkdir(exist_ok=True)
        for name, _ in stage(args.cache, fetch=True):
            print("Verified", name)
    else:
        verify(capture(args.cache))
