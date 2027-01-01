"""One trusted synthetic guest, with scoped credentials and no simulation fallback."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

from vander import Client

FIRST = [-5, 0, 2, 11]
SECOND = [1000000, -1000000, 3]
OPTIONS = dict(task="demo-task", budget_u=3000, ttl_s=45, template="python-v1")


def require_guest(client):
    info = client.system()
    if info["mode"] != "firecracker-dev":
        raise RuntimeError("Requires the firecracker-dev backend")
    return info


def validate(values):
    if (type(values) is not list or not 1 <= len(values) <= 256 or
            any(type(n) is not int or abs(n) > 1000000 for n in values)):
        raise ValueError("Expected 1–256 integers between -1000000 and 1000000")


def expected(values, sequence):
    return dict(sum=sum(values), count=len(values), min=min(values), max=max(values),
                sequence=sequence)


def summary(client, box, values=None):
    """Write only the fixed input file, or read guest memory without writing."""
    if values is not None:
        validate(values)
    require_guest(client)
    argv = ["last-result"]
    if values is not None:
        client.write(box, "data.json", json.dumps(values, separators=(",", ":")))
        argv = ["json-summary", "data.json"]
    op = client.wait(client.start(box, argv, timeout_s=5))
    frames = list(client.events(op["id"]))
    if (not frames or frames[-1]["channel"] != "exit" or frames[-1]["exit_code"] != 0
            or any(f["channel"] != "stdout" for f in frames[:-1])):
        raise RuntimeError("Guest command failed")
    result = json.loads("".join(f["data"] for f in frames[:-1]))
    if (type(result) is not dict or set(result) != {"sum","count","min","max","sequence"}
            or any(type(n) is not int for n in result.values())
            or not 1 <= result["sequence"] < 2**32):
        raise RuntimeError("Invalid guest result")
    if values is not None and result != expected(values, result["sequence"]):
        raise RuntimeError("Incorrect guest result")
    return result


def stdio(box):
    """Use a dedicated MCP process without forwarding any owner credential."""
    env = {k: os.environ[k] for k in ("VANDER_URL","VANDER_KEY","PATH","SYSTEMROOT") if k in os.environ}
    env.update(VANDER_BOX=box, VANDER_ENABLE_SUMMARY="1")
    requests = [dict(jsonrpc="2.0", id=0, method="initialize", params=dict(
        protocolVersion="2025-06-18", capabilities={}, clientInfo=dict(name="trial", version="1"))),
        dict(jsonrpc="2.0", method="notifications/initialized")]
    actions = [("summary", {"values":FIRST}), ("pause", {}), ("resume", {}),
               ("last_result", {}), ("summary", {"values":SECOND})]
    for index, (name, args) in enumerate(actions, 1):
        requests.append(dict(jsonrpc="2.0", id=index, method="tools/call",
                             params=dict(name=name, arguments=args)))
    proc = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("mcp_stdio.py"))],
                          env=env, text=True, timeout=40, check=True, stdout=subprocess.PIPE,
                          input="".join(json.dumps(r)+"\n" for r in requests))
    responses = [json.loads(line) for line in proc.stdout.splitlines()]
    if [r["id"] for r in responses] != list(range(6)):
        raise RuntimeError("MCP response mismatch")
    for response in responses:
        if "result" not in response or response["result"].get("isError"):
            raise RuntimeError(f"MCP request {response['id']} failed")
    return [json.loads(responses[i]["result"]["content"][0]["text"]) for i in (1,4,5)]


def journey(mcp=False):
    client = Client(os.environ["VANDER_KEY"], os.environ["VANDER_URL"])
    if require_guest(client)["task"] != OPTIONS["task"]:
        raise RuntimeError("Use the dedicated demo-task key")
    with client.sandbox(**OPTIONS, key=uuid.uuid4().hex) as box:
        if mcp:
            first, restored, second = stdio(box)
        else:
            first = summary(client, box, FIRST)
            client.pause(box)
            if client.inspect(box)["state"] != "PAUSED":
                raise RuntimeError("Pause not confirmed")
            client.resume(box)
            if client.inspect(box)["state"] != "READY":
                raise RuntimeError("Restore not confirmed")
            restored = summary(client, box)
            second = summary(client, box, SECOND)
        if first != expected(FIRST, 1) or restored != first or second != expected(SECOND, 2):
            raise RuntimeError("Guest state did not survive restore")
    samples = client.samples(box)["items"]
    if (not samples or samples[0]["phase"] != "boot" or samples[-1]["phase"] != "stop"
            or samples[-1]["pids"] != 0 or not any(row["stored_bytes"] > 0 for row in samples)):
        raise RuntimeError("Incomplete VM lifecycle evidence")
    usage = client.usage(box)
    receipt = client.receipt(OPTIONS["task"])
    attempts = [a for a in receipt["attempts"] if a["sandbox"] == box]
    if (usage["final"] is not True or usage["held_u"] != 0 or len(attempts) != 1 or
            not 0 <= usage["spent_u"] <= OPTIONS["budget_u"] or
            sum(p["gross_u"] for p in attempts[0]["periods"]) != usage["spent_u"]):
        raise RuntimeError("Incomplete final receipt")
    return dict(box=box, first=first, restored=restored, second=second, samples=samples,
                usage=usage, attempt=attempts[0], receipt_version=receipt["receipt_version"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mcp", action="store_true")
    print(json.dumps(journey(**vars(parser.parse_args()))))
