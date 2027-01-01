# R045 · Restricted Linux terminal drill

The [Linux development worker](../../runner/worker.py) runs a fixed Python menu over a fresh PTY. Both input and output must be terminals. The process sees three synthetic numbers, 3, 7 and 11. There is no shell, executable selection, customer file, network, environment injection or arbitrary terminal input. The child runs in the existing Bubblewrap namespaces with a read-only workspace and no capabilities. The parent owns the PTY master. The slave is connected only to standard input and output. Monitor accounting stays on a separate stderr pipe. The worker disables echo and carriage-return translation, closes its copy of the slave after spawn, drains to hangup and releases the master on every path.

## Through the existing SDK

With an authorized client and a READY box on `linux-dev`, submit the bounded choices through the normal command API. This requires run and files privileges and the existing task reservation. Output arrives as sequenced events. A completed replay has no new job or charge.

```python
ticket = client.start(box, ["pty-demo", "sum", "count"], timeout_s=3)
frames = list(client.events(ticket["id"]))
assert [frames[2]["data"], frames[4]["data"]] == ["21\n", "3\n"]
assert frames[-1]["exit_code"] == 0
assert list(client.events(ticket["id"], after=2)) == frames[2:]
```

## Local interactive mode

The trusted embedding application can decide after seeing each prompt. The reply callback runs synchronously and must return promptly. This example requests a second aggregate after observing the first one.

```python
from runner.worker import run

output = []
def respond():
    if len(output) == 2:
        return "count"
    return "sum" if output[-2] == "3\n" else "quit"

usage = run(["pty-demo"], {}, 2, lambda _, line: output.append(line), reply=respond)
assert usage["exit_code"] == 0 and "21\n" in output
```

Seven selections plus quit bound the session. The worker rejects unexpected controls and excess choices. The SDK supplies selections at submission. It cannot attach to a running PTY or send arbitrary keystrokes. Production and Firecracker admission are unchanged. This is suitable for trusted Linux development only.

## Reproduce

Use a regular Ubuntu account with user namespaces and Bubblewrap. The retention test needs about 65 seconds. The tests use a private temporary SQLite database and loopback port.

```sh
VANDER_PTY_EXPIRY=1 python3 -B -m unittest -v runner.test_worker control.test_pty
```

[Worker tests](../../runner/test_worker.py) check live prompt replies, input restrictions, the command limit, the exit-124 deadline, cancellation and open descriptor cleanup. [SDK tests](../../control/test_pty.py) check scoped access, metering, resumed output, cancellation after the first frame and release of holds. Termination removes output immediately. The separate retention check keeps the sandbox READY, confirms replay five seconds before the retention threshold and sweeps one second after it. The expected response is HTTP 410 GONE with the original operation still succeeded.
