"""Local Vander v1 client and CLI. Python 3.11+, no third-party dependencies."""
import argparse
import http.client
import json
import os
import re
import sys
import socket
import threading
import time
import uuid
from contextlib import contextmanager
from urllib.parse import urlencode, urlsplit


class APIError(RuntimeError):
    def __init__(self, status, detail, key):
        self.status = status
        self.code = detail.get("code", "HTTP_ERROR")
        self.request_id = detail.get("request_id")
        self.key_id = detail.get("key_id")
        self.idempotency_key = key
        super().__init__(f"HTTP {status} {self.code} request={self.request_id}")


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
        raise ValueError("Invalid resource ID")
    return value


def validate_terminal(control):
    if control.keys() == {"input"} and control["input"] in ("sum", "count", "quit"):
        return
    if control.keys() == {"rows", "cols"} and all(
            type(n) is int and 1 <= n <= 500 for n in control.values()):
        return
    raise ValueError("Supply one terminal choice or both dimensions (1–500)")


def frames(lines, after=0):
    pending = None
    for line in lines:
        if len(line) > 1_048_576:
            raise RuntimeError("Oversized stream frame")
        if line.startswith(b"data:"):
            if pending is not None:
                raise RuntimeError("Invalid stream envelope")
            pending = line[5:]
            continue
        if line not in (b"\n", b"\r\n") or pending is None:
            continue
        item = json.loads(pending)
        pending = None
        if (type(item) is not dict or set(item) != {"seq", "channel", "data", "exit_code"}
                or type(item["seq"]) is not int or not 1 <= item["seq"] <= 2**53 - 1
                or item["channel"] not in ("stdout", "stderr", "exit", "timeout", "cancelled")
                or type(item["data"]) is not str or type(item["exit_code"]) not in (int, type(None))
                or item["channel"] == "exit" and item["exit_code"] is None):
            raise RuntimeError("Invalid stream frame")
        if item["seq"] <= after:
            continue
        if item["seq"] != after + 1:
            raise RuntimeError("Stream gap")
        after += 1
        yield item
        if item["channel"] in ("exit", "timeout", "cancelled"):
            return
    raise RuntimeError("Missing terminal event")


def translate(provider, params, *, task, budget_u):
    """Explicit compatibility subset for pre-approved templates."""
    if provider not in ("e2b", "daytona"):
        raise ValueError("Unknown provider")
    field = "template" if provider == "e2b" else "snapshot"
    if set(params) - {field, "timeout"} or params.get(field) != "python-v1":
        raise ValueError("UnsupportedFeature")
    ttl = params.get("timeout", 600)
    if type(ttl) is not int or not 30 <= ttl <= 3600:
        raise ValueError("Unsupported timeout")
    return dict(task=task, template=params[field], ttl_s=ttl, budget_u=budget_u)


def _interrupt_at(sock, deadline):
    # A platform timer may wake a clock tick early. Never turn our own deadline
    # into an apparent peer disconnect with a different retry policy.
    while (remaining := deadline - time.monotonic()) > 0:
        time.sleep(remaining)
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


class Client:
    def __init__(self, key=None, endpoint=None, *, deadline_ms=None):
        if deadline_ms is None:
            deadline_ms = int(os.getenv("VANDER_DEADLINE_MS", "30000"))
        if type(deadline_ms) is not int or not 1 <= deadline_ms <= 2**31 - 1:
            raise ValueError("Invalid transport deadline")
        self.deadline_s = deadline_ms / 1000
        self._key = key or os.environ["VANDER_KEY"]
        url = urlsplit(endpoint or os.getenv("VANDER_URL", "http://127.0.0.1:8787"))
        if (url.scheme != "http" or url.hostname != "127.0.0.1" or url.username is not None
                or url.path not in ("", "/") or url.query or url.fragment):
            raise ValueError("Use a numeric IPv4 loopback origin")
        self.port = url.port or 80

    @contextmanager
    def _open(self, method, path, body=None, key=None, revision=None, deadline=None):
        headers = {"Authorization": "Bearer " + self._key}
        if method != "GET":
            key = key or uuid.uuid4().hex
            headers["Idempotency-Key"] = key
        if revision is not None:
            headers["If-Match"] = f'"{int(revision)}"'
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if deadline is None:
            deadline = time.monotonic() + self.deadline_s
        for attempt in range(3):
            left = deadline - time.monotonic()
            if left <= 0:
                break
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=left)
            timer = response = None
            sent = False
            delay = .1 * (attempt + 1)
            try:
                conn.connect()
                # A peer sending a slow trickle must not reset the request deadline.
                timer = threading.Timer(max(0, deadline - time.monotonic()), _interrupt_at,
                                        args=(conn.sock, deadline))
                timer.daemon = True
                timer.start()
                conn.request(method, "/v1" + path, payload, headers)
                response = conn.getresponse()
                if 200 <= response.status < 300:
                    if method == "GET" and path.partition("?")[0].endswith("/events"):
                        if response.headers.get_content_type() != "text/event-stream":
                            raise RuntimeError("Invalid stream media type")
                        value = response
                    else:
                        value = None if response.status == 204 else json.loads(response.read())
                    if time.monotonic() >= deadline:
                        break
                    sent = True
                    yield value
                    return
                retry = response.getheader("Retry-After")
                if (response.status not in (429, 503) or attempt == 2 or
                        retry is not None and (not retry.isascii() or not retry.isdigit() or len(retry)>2 or int(retry)>5)):
                    try:
                        detail = json.loads(response.read(65536))
                    except ValueError:
                        detail = {}
                    if time.monotonic() >= deadline:
                        break
                    raise APIError(response.status, detail if isinstance(detail, dict) else {}, key)
                delay = float(retry or .2)
            except (OSError, http.client.HTTPException) as exc:
                if sent:
                    raise
                if time.monotonic() >= deadline:
                    break
                if attempt == 2:
                    raise ConnectionError(f"Ambiguous response, replay key={key}") from exc
            finally:
                if timer is not None:
                    timer.cancel()
                if response is not None:
                    response.close()
                conn.close()
            if time.monotonic() + delay >= deadline:
                break
            time.sleep(delay)
        raise TimeoutError(f"Request deadline, replay key={key}")

    def request(self, method, path, **kwargs):
        with self._open(method, path, **kwargs) as value:
            return value

    def issue(self, project, task, scopes=("run", "files", "read", "stop"), ttl_s=900, key=None):
        return self.request("POST", "/keys", body=dict(project=project, task=task,
                            scopes=list(scopes), ttl_s=ttl_s), key=key)

    def revoke(self, key_id, key=None):
        return self.request("DELETE", "/keys/" + identifier(key_id), key=key)

    def system(self):
        return self.request("GET", "/system")

    def tree(self, box):
        return self.request("GET", f"/sandboxes/{identifier(box)}/tree")

    def samples(self, box):
        return self.request("GET", f"/sandboxes/{identifier(box)}/samples")

    def poll(self, operation):
        return self.request("GET", "/operations/" + identifier(operation))

    def cancel(self, operation, key=None):
        return self.request("POST", "/operations/" + identifier(operation) + "/cancel", key=key)

    def terminal(self, operation, *, key=None, **control):
        """Send input='sum'|'count'|'quit' or rows=24, cols=80. Ack seq is independent of events."""
        validate_terminal(control)
        if key is not None and (type(key) is not str or not re.fullmatch(r"[!-~]{1,128}", key)):
            raise ValueError("Invalid idempotency key")
        ack = self.request("POST", f"/operations/{identifier(operation)}/terminal", body=control, key=key)
        if (type(ack) is not dict or ack.get("id") != operation or type(ack.get("seq")) is not int
                or not 1 <= ack["seq"] < 2**53):
            raise RuntimeError("Invalid terminal acknowledgement")
        return ack

    def wait(self, op, timeout_s=30, *, poll_s=None):
        if poll_s is not None and not .025 <= poll_s <= 1:
            raise ValueError("Polling interval must be 25–1000 ms")
        started = time.monotonic()
        deadline = started + min(timeout_s, self.deadline_s)
        original = op["id"], op["resource"]
        while op["status"] == "pending":
            if time.monotonic() >= deadline:
                raise TimeoutError("Poll " + original[0])
            elapsed = time.monotonic() - started
            delay = poll_s or (.025 if elapsed < .075 else .075 if elapsed < 1 else .15)
            time.sleep(min(delay, max(0, deadline - time.monotonic())))
            op = self.request("GET", "/operations/" + identifier(original[0]), deadline=deadline)
            if original != (op["id"], op["resource"]):
                raise RuntimeError("Operation identity changed")
        if op["status"] != "succeeded":
            raise RuntimeError(f"Operation failed {original[0]} ({op.get('error') or op['status']})")
        return op

    def create(self, task, budget_u, ttl_s=600, template="python-v1", key=None):
        return self.request("POST", "/sandboxes", key=key, body=dict(
            task=task, budget_u=budget_u, ttl_s=ttl_s, template=template))

    @contextmanager
    def sandbox(self, **options):
        op = self.create(**options)
        box = identifier(op["resource"])
        try:
            self.wait(op)
            yield box
        finally:
            self.stop(box)

    def inspect(self, box):
        state = self.request("GET", "/sandboxes/" + identifier(box))
        if state["id"] != box:
            raise RuntimeError("Resource mismatch")
        return state

    def mutate(self, box, action, body=None, key=None, revision=None):
        if action not in ("pause", "resume", "files", "commands", "fork", "preview"):
            raise ValueError("Unsupported action")
        if revision is None:
            revision = self.inspect(box)["revision"]
        if type(revision) is not int or not 1 <= revision <= 2**53 - 1:
            raise ValueError("Invalid sandbox revision")
        op = self.request("PUT" if action == "files" else "POST",
                          f"/sandboxes/{identifier(box)}/{action}", body=body, key=key, revision=revision)
        if action not in ("fork", "preview") and op["resource"] != box:
            raise RuntimeError("Resource mismatch")
        return op

    def fork(self, box, *, task, budget_u, ttl_s=45, template="python-v1", key=None, revision=None):
        op = self.mutate(box, "fork", dict(task=task, budget_u=budget_u, ttl_s=ttl_s,
                                         template=template), key, revision)
        if op["resource"] == box:
            raise RuntimeError("Fork returned parent")
        return self.wait(op)

    def pause(self, box):
        return self.wait(self.mutate(box, "pause"))

    def resume(self, box):
        return self.wait(self.mutate(box, "resume"))

    def write(self, box, path, text, key=None, revision=None):
        return self.wait(self.mutate(box, "files", dict(path=path, text=text), key, revision))

    def read(self, box, path):
        return self.request("GET", f"/sandboxes/{identifier(box)}/files?" + urlencode(dict(path=path)))["text"]

    def events(self, operation, after=0):
        if type(after) is not int or not 0 <= after <= 2**53 - 1:
            raise ValueError("Invalid stream cursor")
        path = f"/operations/{identifier(operation)}/events?after={int(after)}"
        deadline = time.monotonic() + self.deadline_s
        try:
            with self._open("GET", path, deadline=deadline) as response:
                for frame in frames(iter(lambda: response.readline(1_048_577), b""), after):
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    after = frame["seq"]
                    yield frame
        except APIError:
            raise
        except (RuntimeError, OSError, http.client.HTTPException, ValueError) as exc:
            resume = f"operation={operation} after={after}"
            if isinstance(exc, TimeoutError) or time.monotonic() >= deadline:
                raise TimeoutError("Stream deadline, " + resume) from exc
            raise ConnectionError("Stream interrupted, " + resume) from exc

    def start(self, box, argv, timeout_s=30, key=None, revision=None):
        """Submit once and retain the operation ID for streaming, replay and cancellation."""
        return self.mutate(box, "commands", dict(argv=list(argv), timeout_s=timeout_s), key, revision)

    def run(self, box, argv, timeout_s=30):
        op = self.start(box, argv, timeout_s)
        yield from self.events(op["id"])

    def usage(self, box):
        return self.request("GET", f"/sandboxes/{identifier(box)}/usage")

    def receipt(self, task):
        return self.request("GET", f"/tasks/{identifier(task)}/receipt")

    def stop(self, box, key=None):
        op = self.request("DELETE", "/sandboxes/" + identifier(box), key=key)
        if op["resource"] != box:
            raise RuntimeError("Resource mismatch")
        return self.wait(op)


def main():
    parser = argparse.ArgumentParser(prog="vander")
    sub = parser.add_subparsers(required=True, dest="action")
    p = sub.add_parser("create")
    p.add_argument("task")
    p.add_argument("--budget-u", type=int, required=True)
    p.add_argument("--ttl-s", type=int, default=600)
    p.add_argument("--wait", action="store_true", help="Wait for a pending creation")
    p.add_argument("--key", required=True, help="Unique idempotency ID, reuse only on retry")
    sub.add_parser("system")
    sub.add_parser("firecracker", help="Run the scoped synthetic guest recovery journey")
    for name in ("tree", "samples", "start", "inspect", "pause", "resume", "usage", "stop", "read", "write", "run"):
        cmd = sub.add_parser(name)
        cmd.add_argument("box")
        if name in ("read", "write"):
            cmd.add_argument("path")
        if name == "write":
            cmd.add_argument("text")
        if name == "stop":
            cmd.add_argument("--key", help="Original idempotency ID for replay")
        if name in ("write", "start"):
            cmd.add_argument("--key", help="Original idempotency ID for replay")
            cmd.add_argument("--revision", type=int, help="Original sandbox revision")
        if name in ("run", "start"):
            cmd.add_argument("--timeout-s", type=int, default=30)
            cmd.add_argument("argv", nargs="+")
    sub.add_parser("receipt").add_argument("task")
    for name in ("poll", "cancel", "events", "terminal"):
        cmd = sub.add_parser(name)
        cmd.add_argument("operation")
        if name in ("cancel", "terminal"):
            cmd.add_argument("--key", help="Original idempotency ID for replay")
        if name == "terminal":
            cmd.add_argument("--input", choices=("sum", "count", "quit"), default=argparse.SUPPRESS)
            for dimension in ("--rows", "--cols"):
                cmd.add_argument(dimension, type=int, default=argparse.SUPPRESS)
        if name == "events":
            cmd.add_argument("--after", type=int, default=0)
            cmd.add_argument("--limit", type=int, help="Return after 1–256 events")
    options = vars(parser.parse_args())
    action = options.pop("action")
    if action == "firecracker":
        from firecracker import journey
        print(json.dumps(journey()))
        return 0
    if action in ("start", "write"):
        if (options["key"] is None) != (options["revision"] is None) or options["key"] == "":
            parser.error("Supply --key and --revision together for replay")
    wait = options.pop("wait", False)
    limit = options.pop("limit", None)
    if limit is not None and not 1 <= limit <= 256:
        parser.error("Supply --limit between 1 and 256")
    client = Client()
    result = getattr(client, action)(**options)
    if wait:
        result = client.wait(result)
    if action in ("run", "events"):
        for count, event in enumerate(result, 1):
            print(json.dumps(event), flush=True)
            if event["channel"] == "exit":
                return event["exit_code"]
            if event["channel"] == "cancelled":
                return 130
            if event["channel"] == "timeout":
                return 124
            if count == limit:
                return 0
        return 124
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except APIError as exc:
        print(json.dumps(dict(status=exc.status, code=exc.code, request_id=exc.request_id,
                              idempotency_key=exc.idempotency_key)), file=sys.stderr)
        raise SystemExit(1)
    except TimeoutError as exc:
        print(json.dumps(dict(code="DEADLINE", error=str(exc))), file=sys.stderr)
        raise SystemExit(124)
    except (RuntimeError, OSError, ValueError, KeyError, http.client.HTTPException) as exc:
        print(json.dumps(dict(error=str(exc))), file=sys.stderr)
        raise SystemExit(1)
