"""Offline recipe translation. Importing or compiling never opens a connection."""
import re

from clients.vander import identifier, translate

PROFILES = {
    "e2b-python@2.68.1": ("template", "timeout", 1, "kill"),
    "e2b-js@2.68.0": ("template", "timeoutMs", 1000, "kill"),
    "daytona-api@v0.190.0": ("snapshot", "ttl_s", 1, "delete"),
    "nightona@3a0af2b34cf789ce5cb9385ef1d8b17cc65c977c": ("snapshot", "ttl_s", 1, "delete"),
}


class UnsupportedFeature(ValueError):
    pass


def require(condition):
    if not condition:
        raise UnsupportedFeature("Unsupported migration request")


def seconds(value, scale, low, high):
    require(type(value) is int and value % scale == 0 and low*scale <= value <= high*scale)
    return value // scale


def plan(profile, recipe, *, task, budget_u):
    """Translate one complete lifecycle before dispatch. All inputs use JSON types."""
    require(isinstance(profile, str) and profile in PROFILES)
    image, ttl, scale, end = PROFILES[profile]
    e2b = image == "template"
    require(type(budget_u) is int and 140 <= budget_u <= 1_000_000)
    try:
        identifier(task)
    except ValueError:
        raise UnsupportedFeature("Invalid task") from None
    require(isinstance(recipe, list) and 2 <= len(recipe) <= 100)
    create = recipe[0]
    require(isinstance(create, dict) and set(create) == {"op", image, ttl})
    require(create["op"] == "create" and create[image] == "python-v1")
    require(recipe[-1] == {"op": end})
    options = translate("e2b" if e2b else "daytona",
                        {image: create[image], "timeout": seconds(create[ttl], scale, 30, 3600)},
                        task=task, budget_u=budget_u)
    steps = [{"method": "create", "args": options}]
    paused = False
    for step in recipe[1:-1]:
        require(isinstance(step, dict))
        op = step.get("op")
        fields = set(step)
        args = {}
        if e2b and op in ("connect", "pause", "resume"):
            require(fields == {"op"})
            if op == "connect":
                op = "inspect"
            else:
                require(paused == (op == "resume"))
                paused = op == "pause"
        elif not paused and op in ("write", "read"):
            require(fields == ({"op", "path", "text"} if op == "write" else {"op", "path"}))
            path = step["path"]
            require(isinstance(path, str) and re.fullmatch(r"[A-Za-z0-9_-][\w.-]{0,126}", path, re.ASCII))
            args["path"] = path
            if op == "write":
                text = step["text"]
                require(isinstance(text, str) and "\0" not in text)
                require(len(text.encode("utf8", "replace")) <= 65536 and not re.search(r"[\ud800-\udfff]", text))
                args["text"] = text
        elif not paused and op == "exec":
            timeout = ttl if e2b else "timeout_s"
            require(fields == {"op", "argv", timeout})
            argv = step["argv"]
            require(isinstance(argv, list) and 1 <= len(argv) <= 64)
            require(all(isinstance(a, str) and re.fullmatch(r"[A-Za-z0-9_.=-]{1,128}", a) for a in argv))
            require(argv in (["pwd"], ["python", "hello.py"]) or
                    (argv[0] == "echo" and len(argv)>1) or
                    (argv[0] == "cat" and len(argv)==2 and re.fullmatch(r"[A-Za-z0-9_][\w.-]*", argv[1])))
            args = dict(argv=argv.copy(), timeout_s=seconds(step[timeout], scale, 1, 300))
            op = "run"
        else:
            raise UnsupportedFeature("Unsupported operation or invalid state")
        steps.append({"method": op, "args": args})
    return steps + [{"method": "stop", "args": {}}]


def replay(client, profile, recipe, *, task, budget_u, key):
    """Dispatch via injected Vander client. Never reuse key for a new workflow."""
    steps = plan(profile, recipe, task=task, budget_u=budget_u)
    identifier(key)
    output = []
    with client.sandbox(**steps[0]["args"], key=key) as box:
        for step in steps[1:-1]:
            method = step["method"]
            value = getattr(client, method)(box, **step["args"])
            if method == "run":
                value = list(value)
                output.append(value)
                if value[-1]["channel"] != "exit" or value[-1]["exit_code"] != 0:
                    break
            else:
                output.append(value)
    return output
