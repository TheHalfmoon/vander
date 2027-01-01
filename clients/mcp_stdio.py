"""Restricted JSON-RPC MCP server. One pre-provisioned sandbox, stdio only."""
import json
import os
import sys
from vander import Client, identifier

TOOLS = {
    "usage": ("Inspect current cost and holds", {}),
    "read": ("Read a UTF-8 sandbox file", {"path": {"type": "string", "maxLength": 255}}),
    "run": ("Run one fixed safe lab diagnostic", {"command": {"type": "string", "enum": ["pwd"]}}),
    "stop": ("Terminate the assigned sandbox", {}),
}


def invoke(c, box, name, args):
    if name not in TOOLS or type(args) is not dict or set(args) != set(TOOLS[name][1]):
        raise ValueError
    if name == "read":
        path = args["path"]
        if not isinstance(path, str) or not 0 < len(path) <= 255 or any(
                p in ("", ".", "..") for p in path.split("/")) or "\\" in path or ":" in path:
            raise ValueError
        return c.read(box, path)
    if name == "run":
        if args["command"] != "pwd":
            raise ValueError
        return list(c.run(box, ["pwd"], timeout_s=5))
    if name == "stop":
        return c.stop(box)
    return c.usage(box)


def dispatch(c, box, req):
    method = req["method"]
    if method == "initialize":
        return dict(protocolVersion="2025-06-18", capabilities={"tools": {}},
                    serverInfo=dict(name="vander-lab", version="0.1.0"))
    if method == "ping":
        return {}
    if method == "tools/list":
        return dict(tools=[dict(name=k, description=d, inputSchema=dict(
            type="object", properties=p, required=list(p), additionalProperties=False))
            for k, (d, p) in TOOLS.items()])
    if method == "tools/call":
        params = req["params"]
        try:
            value = invoke(c, box, params["name"], params.get("arguments", {}))
            return dict(content=[dict(type="text", text=json.dumps(value))])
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
