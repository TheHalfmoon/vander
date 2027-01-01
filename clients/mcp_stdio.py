"""Restricted JSON-RPC MCP server. One pre-provisioned sandbox, stdio only."""
import json
import os
import sys
from vander import APIError, Client, identifier, validate_terminal

OP = {"operation": {"type": "string", "pattern": "^[a-zA-Z0-9_-]{1,128}$"}}
DIMENSION = {"type": "integer", "minimum": 1, "maximum": 500}

TOOLS = {
    "system": ("Read task identity and runtime mode", {}),
    "tree": ("List file paths and sizes in bytes", {}),
    "samples": ("Read measured Linux command samples", {}),
    "start": ("Submit a fixed diagnostic", {"command": {"type": "string", "enum": ["pwd", "stream-demo"]}}),
    "poll": ("Check a diagnostic operation", OP),
    "events": ("Read diagnostic output after a sequence number", dict(OP, after={"type": "integer", "minimum": 0})),
    "cancel": ("Cancel a pending operation in the assigned sandbox", OP),
    "usage": ("Inspect current cost and holds", {}),
    "read": ("Read a UTF-8 sandbox file", {"path": {"type": "string", "maxLength": 255}}),
    "run": ("Run one fixed safe lab diagnostic", {"command": {"type": "string", "enum": ["pwd"]}}),
    "stop": ("Terminate the assigned sandbox", {}),
}

REPLAY = {
    "key": {"type": "string", "minLength": 1, "maxLength": 128, "pattern": "^[!-~]+$"},
    "revision": {"type": "integer", "minimum": 1, "maximum": 2**53-1},
}


def input_schema(name, fields):
    schema = dict(type="object", properties=fields, required=list(fields), additionalProperties=False)
    if name == "start":
        schema.update(properties=fields | REPLAY, dependentRequired={"key": ["revision"], "revision": ["key"]})
    elif name in ("cancel", "stop"):
        schema.update(properties=dict(fields, key=REPLAY["key"]))
    elif name == "terminal":
        schema.update(properties=dict(fields, key=REPLAY["key"], rows=DIMENSION, cols=DIMENSION,
                                      input={"type": "string", "enum": ["sum", "count", "quit"]}),
                      oneOf=[{"required": ["input"]}, {"required": ["rows", "cols"]}],
                      dependentRequired={"rows": ["cols"], "cols": ["rows"]})
    elif name == "events":
        schema.update(properties=dict(fields, limit={"type": "integer", "minimum": 1, "maximum": 256}))
    return schema


GUEST_TOOLS = {
    "summary": ("Replace data.json and summarize synthetic integers in the assigned guest",
                {"values": {"type": "array", "minItems": 1, "maxItems": 256,
                            "items": {"type": "integer", "minimum": -1000000, "maximum": 1000000}}}),
    "last_result": ("Read the last summary from guest memory", {}),
    "pause": ("Pause the assigned guest and save memory", {}),
    "resume": ("Restore the assigned guest", {}),
}


def enabled_tools():
    tools = TOOLS.copy()
    if os.getenv("VANDER_ENABLE_SUMMARY") == "1":
        tools.update(GUEST_TOOLS)
    if os.getenv("VANDER_ENABLE_TERMINAL") == "1":
        tools["start"] = ("Submit a diagnostic or open a 30 second live pty-demo",
                          {"command": {"type": "string", "enum": ["pwd", "stream-demo", "pty-demo"]}})
        tools["terminal"] = ("Send a menu choice or resize the assigned live pty-demo", OP)
    return tools


def invoke(c, box, name, args, progress=None):
    tools = enabled_tools()
    if name not in tools or type(args) is not dict:
        raise ValueError
    schema = input_schema(name, tools[name][1])
    if not set(schema["required"]) <= args.keys() <= schema["properties"].keys():
        raise ValueError
    replay = {k: args[k] for k in REPLAY if k in args}
    if name == "start" and replay and replay.keys() != REPLAY.keys():
        raise ValueError
    if "key" in replay and (type(replay["key"]) is not str or not 1 <= len(replay["key"]) <= 128
                            or not all("!" <= ch <= "~" for ch in replay["key"])):
        raise ValueError
    if "revision" in replay and (type(replay["revision"]) is not int or not 1 <= replay["revision"] < 2**53):
        raise ValueError
    if name in GUEST_TOOLS:
        from firecracker import require_guest, summary, validate
        if name == "summary":
            validate(args["values"])
            return summary(c, box, args["values"])
        if name == "last_result":
            return summary(c, box)
        require_guest(c)
        return getattr(c, name)(box)
    if name == "system":
        return c.system()
    if name in ("tree", "samples"):
        return getattr(c, name)(box)
    if name == "start":
        if args["command"] == "pty-demo" and "terminal" in tools:
            return c.start(box, ["pty-demo", "live"], timeout_s=30, **replay)
        if args["command"] not in ("pwd", "stream-demo"):
            raise ValueError
        return c.start(box, [args["command"]], timeout_s=5, **replay)
    if name in ("poll", "events", "cancel", "terminal"):
        operation = identifier(args["operation"])
        if name == "terminal":
            control = {k: v for k, v in args.items() if k in ("input", "rows", "cols")}
            validate_terminal(control)
        if name == "events" and "limit" in args and (
                type(args["limit"]) is not int or not 1 <= args["limit"] <= 256):
            raise ValueError
        state = c.poll(operation)
        if state["resource"] != box or state["id"] != operation:
            raise ValueError
        if name == "poll":
            return state
        if name == "cancel":
            return c.cancel(operation, **replay)
        if name == "terminal":
            return c.terminal(operation, **control, **replay)
        output = []
        for frame in c.events(operation, args["after"]):
            output.append(frame)
            if progress:
                progress(frame)
            if len(output) == args.get("limit"):
                break
        return output
    if name == "read":
        path = args["path"]
        if not isinstance(path, str) or not 0 < len(path) <= 255 or any(
                p in ("", ".", "..") for p in path.split("/")) or "\\" in path or ":" in path:
            raise ValueError
        return c.read(box, path)
    if name == "run":
        if args["command"] != "pwd":
            raise ValueError
        output = []
        for frame in c.run(box, ["pwd"], timeout_s=5):
            output.append(frame)
            if progress:
                progress(frame)
        return output
    if name == "stop":
        return c.stop(box, **replay)
    return c.usage(box)


def dispatch(c, box, req):
    method = req["method"]
    if method == "initialize":
        return dict(protocolVersion="2025-06-18", capabilities={"tools": {}},
                    serverInfo=dict(name="vander-lab", version="0.1.0"))
    if method == "ping":
        return {}
    if method == "tools/list":
        return dict(tools=[dict(name=k, description=d, inputSchema=input_schema(k, p))
            for k, (d, p) in enabled_tools().items()])
    if method == "tools/call":
        params = req["params"]
        partial = []
        try:
            token = params.get("_meta", {}).get("progressToken")

            def progress(frame):
                partial.append(frame)
                if type(token) in (str, int):
                    payload = dict(progressToken=token, progress=frame["seq"], message=json.dumps(frame))
                    print(json.dumps(dict(jsonrpc="2.0", method="notifications/progress", params=payload)), flush=True)

            value = invoke(c, box, params["name"], params.get("arguments", {}), progress)
            return dict(content=[dict(type="text", text=json.dumps(value))])
        except APIError as exc:
            return dict(isError=True, content=[dict(type="text", text=json.dumps(
                dict(status=exc.status, code=exc.code, request_id=exc.request_id)))])
        except TimeoutError as exc:
            return dict(isError=True, content=[dict(type="text", text=json.dumps(
                dict(code="DEADLINE", error=str(exc), partial=partial)))])
        except ConnectionError as exc:
            return dict(isError=True, content=[dict(type="text", text=json.dumps(
                dict(code="INTERRUPTED", error=str(exc), partial=partial)))])
        except Exception:
            return dict(isError=True, content=[dict(type="text", text="Denied or unavailable")])
    raise LookupError


def main():
    client = Client()
    box = identifier(os.environ["VANDER_BOX"])
    while raw := sys.stdin.buffer.readline(65537):
        if len(raw) > 65536:
            raise SystemExit("Frame too large")
        response = dict(jsonrpc="2.0", id=None)
        try:
            req = json.loads(raw)
            if req.get("jsonrpc") != "2.0":
                raise ValueError
            if "id" not in req:
                continue
            response["id"] = req["id"]
            response["result"] = dispatch(client, box, req)
        except LookupError:
            response["error"] = dict(code=-32601, message="Unknown method")
        except (AttributeError, ValueError, TypeError, RecursionError):
            response["error"] = dict(code=-32600, message="Invalid request")
        print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
