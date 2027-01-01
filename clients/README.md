# Local developer tools

Python 3.11+ and Node 24. No install, dependencies or cloud credentials. Run from the checkout root against a disposable loopback lab. The default origin is `http://127.0.0.1:8787`. Set VANDER_URL for another local port. Only connect to a trusted local process. The default service simulates commands. Check `system()` before running examples. The optional Linux development worker runs fixed commands and records samples. Use synthetic data only.

## Quickstart

Use a task-scoped VANDER_KEY in the client process. Request read, files, run and stop for the demo task. Set an expiry beyond the intended cleanup window. Keep the owner bearer out of client, agent and MCP environments.

```python
from clients.vander import Client
client = Client()
with client.sandbox(task="demo-task", budget_u=50_000, ttl_s=600) as box:
    client.write(box, "hello.py", "print('ok')")
    print(list(client.run(box, ["python", "hello.py"])))
print(client.usage(box))
```

The [Python](e2e.py) and [TypeScript](e2e.ts) integration scripts use the local VANDER_OWNER only to mint and revoke a transient key. Run sequentially with no other open boxes on demo-task. Both stop on exit and inspect final usage. A failed cleanup requires intervention before relying on a final receipt. On a timeout, replay the original create with its original unique request key and identical body. Persist that key before sending. A repeated issue never yields the secret twice. Recover the key ID from the conflict response and revoke before reissuing. Do not retry stateful actions with a new key after an ambiguous result.

```sh
python -B -m unittest discover -s clients
node --test clients/sdk.test.ts
python -B clients/e2e.py
node clients/e2e.ts
```

### Retrying TypeScript mutations

Save the original revision, request key and arguments before sending. If the acknowledgement is lost, repeat the same call. The explicit revision skips the automatic inspection so a later state change cannot rewrite the original precondition.

```ts
const {revision} = await client.inspect(box)
const requestKey = crypto.randomUUID()
const submit = () => client.start(box, ['pwd'], 3, requestKey, revision)
const operation = await submit()
```

The same optional final argument is available on `client.mutate(box, action, body, requestKey, revision)`. The browser keeps unresolved replay metadata in the current page only. After a reload, reconcile inventory before creating another sandbox. The console requests an additional `fork` scope when issuing a key. Fork copies saved files and reserves credit for a separate sandbox.

## CLI and MCP

```sh
python -B clients/vander.py create demo-task --budget-u 50000 --key UNIQUE_REQUEST_ID
python -B clients/vander.py system
python -B clients/vander.py inspect BOX_ID
python -B clients/vander.py write BOX_ID sample.txt hello
python -B clients/vander.py run BOX_ID cat sample.txt
python -B clients/vander.py tree BOX_ID
python -B clients/vander.py samples BOX_ID
python -B clients/vander.py usage BOX_ID
python -B clients/vander.py pause BOX_ID
python -B clients/vander.py resume BOX_ID
python -B clients/vander.py stop BOX_ID
python -B clients/vander.py receipt demo-task
```

Replace BOX_ID with the returned operation's resource field. The CLI emits JSON and streams one JSON frame per line. Both SDKs expose `system()`, `tree(box)` and `samples(box)`. The last returns an items array with operation ID, CPU and elapsed microseconds, peak KiB, stored bytes and exit code. Simulation leaves it empty. Use `start(box, ["pwd"])` to obtain an operation before streaming. Pass its ID to `events(id, after)`, `poll(id)` or `cancel(id)`. Keep the last delivered sequence for replay.

```sh
python -B clients/vander.py start BOX_ID pwd
python -B clients/vander.py events OPERATION_ID --after 0
python -B clients/vander.py poll OPERATION_ID
```

Use `cancel OPERATION_ID` while a command is pending. Completed commands return HTTP 409. CLI cancellation frames exit with 130, timeout with 124. API errors go to standard error as JSON.

For MCP, provision a dedicated task and scoped key. Set VANDER_BOX to its sandbox ID and run `python -B clients/mcp_stdio.py` under a trusted stdio host speaking JSON-RPC 2.0 with MCP 2025-06-18. Tools expose system, tree, samples, usage, relative UTF-8 file read, a fixed pwd diagnostic and stop. Use start for pwd or the Linux stream-demo, then poll, events or cancel within the assigned sandbox. Pass an integer after cursor to events and an optional MCP progress token for streamed notifications. Require host approval before cancel or stop. Treat returned data as untrusted. This is a restricted protocol subset with no remote listener, shell command strings, owner tools, OAuth or vendor conformance claim.

## Migration limits

[Wire contract](../docs/vander/api.json) and [version targets](../docs/vander/product.md). Python `translate("e2b", {"template":"python-v1"}, task="demo-task", budget_u=50000)` and `translate("daytona", {"snapshot":"python-v1"}, task="demo-task", budget_u=50000)` map explicit approved seeds to create options. An optional timeout here is always a requested lifetime in seconds. Unknown parameters, public links and other seeds are rejected locally. Replace provider file helpers with read/write and consume stdout, stderr and terminal frames before stop. Never map archive to pause. No SDK is imported or patched. Only the small normalized parameter adapters have offline tests. Actual provider version parity, process state restore, live streaming and distributed cancellation require separate integration evidence.
