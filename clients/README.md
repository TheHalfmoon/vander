# Local developer tools

Python 3.11+ and Node 24. No install, dependencies or cloud credentials. Run from the checkout root against a disposable loopback lab. The default origin is `http://127.0.0.1:8787`. Set VANDER_URL for another local port. Only connect to a trusted local process. The default service simulates commands. Check `system()` before running examples. The optional Linux development worker runs fixed commands and records samples. Use synthetic data only.

## Quickstart

### Firecracker development guest

On a trusted Linux KVM lab host with the approved kernel, modules, VMM and jailer staged in a private directory, run the following from the repository root with Python 3.11+ and Node 24. This starts four real guest journeys serially. Each uses a fresh SQLite database, loopback port, disposable owner and dedicated demo-task key. It checks key revocation and removes the temporary database after service shutdown.

```sh
python3 -B clients/firecracker_accept.py --assets ../dev-assets
```

The [recorded runs](testdata/firecracker.jsonl) include the input summaries, memory restoration results, per-phase samples, usage and receipt line. The harness independently reconstructs CPU, RAM and snapshot intervals, the shadow charge and its rounding remainder. Run `python3 -B -m unittest discover -s clients -p test_firecracker.py` to check those records offline, including rejection of a one-unit charge mutation.

For an existing `firecracker-dev` server set VANDER_URL to its numeric loopback HTTP origin and VANDER_KEY to a demo-task key with read, files, run and stop scopes. Keep owner credentials out of this shell. Run one example at a time, with no other open sandbox on the task.

```sh
python3 -B clients/firecracker.py
node clients/firecracker.ts
python3 -B clients/vander.py firecracker
python3 -B clients/firecracker.py --mcp
```

These examples refuse simulation. The development backend maps the python-v1 compatibility name to summary-v1. Only synthetic integer lists are accepted. The examples wait for creation, write data.json, issue json-summary, pause and restore RAM, check last-result without rewriting the input, submit replacement data, then stop and verify the receipt. Each sandbox has a 3,000 µUSD shadow budget and 45-second lifetime. The fixed guest provides neither a Python interpreter nor a shell.

The MCP example owns setup and cleanup in Python. It passes only the scoped key, endpoint and assigned box to a local stdio subprocess with VANDER_ENABLE_SUMMARY=1. That opt-in adds summary, last_result, pause and resume. The summary tool overwrites only data.json. Keep these tools disabled for any untrusted host.

### Simulation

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

### Retrying mutations

Python accepts `key=` and `revision=` on both `start` and `write`. The CLI accepts the pair as `start --key ID --revision 1 BOX pwd` or `write --key ID --revision 1 BOX hello.txt hello`. Use the exact pair from the first request. TypeScript supports both arguments on `write` as well as `start`.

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

## W09 journey replay

The simulation-v1 fixture fixes the clock to one UTC day. Each of the two commands contributes 500,000 CPU µs and 4,096,000,000 MiB·µs of RAM. Cumulative rounding gives 24 µUSD. Pausing and terminating incur no further simulator charge. These explicit totals supersede the planning fixture's illustrative 57 and 114 µUSD for simulator checks only. Both SDKs compare READY → PAUSED → READY revisions 1 → 2 → 3 to the original journey and verify terminal revision 4 (2 on early failure). Replaying termination with the same key must preserve operation identity and the entire receipt. The harness independently checks gross, refund, resource counters and cumulative task net.

With Ubuntu Node 24.15.0, setting VANDER_JOURNEY_MUTATION to `charge` added one µUSD to final usage and failed at charge parity. Setting it to `revision` advanced the paused revision by one and failed at revision parity. Removing the mutation and rerunning uncached passed all six cases in 1.63 s.

Run `go test -v -count=1 ./clients -run TestJourney` from the root with Go 1.23+, Python 3.11+ and a Node 24 build supporting TypeScript. Set VANDER_TEST_PYTHON to the Python executable if python3 is unavailable. That process must find Node on PATH. For the negative control, set VANDER_JOURNEY_MUTATION=echo for one run. Expect an echo parity failure. Clear it and rerun uncached. With WSL Go invoking Windows Python, forward VANDER_JOURNEY_MUTATION through WSLENV.

The harness uses [original inputs and expected output](../docs/vander/journey.json) and [case selection](testdata/journey.json). A disposable HTTP service runs the simulator. Both SDKs check normal output, a timeout frame and HTTP 410 GONE. The latter two are injected after the service authorizes the stream. Each case must release holds and appear exactly once in a final receipt. The test also runs the CLI and a separate stdio MCP process with a scoped credential, verifies progress and denies access to another sandbox on the same task.

On the WSL Go and Windows Python/Node 24 run, the negative control failed at echo parity. After removing the mutation, TestJourney passed in 3.15 s. First stdout took 73.83 ms in Python and 117.83 ms in TypeScript, measured from sandbox creation through file setup and simulated install. All six outcomes had a receipt and zero held. These timings exclude process startup and describe one simulator run. No real cursor retention interval, package installation or guest timing is established.

## Migration limits

[Wire contract](../docs/vander/api.json) and [version targets](../docs/vander/product.md). Python `translate("e2b", {"template":"python-v1"}, task="demo-task", budget_u=50000)` and `translate("daytona", {"snapshot":"python-v1"}, task="demo-task", budget_u=50000)` map explicit approved seeds to create options. An optional timeout here is always a requested lifetime in seconds. Unknown parameters, public links and other seeds are rejected locally. Replace provider file helpers with read/write and consume stdout, stderr and terminal frames before stop. Never map archive to pause. No SDK is imported or patched. Only the small normalized parameter adapters have offline tests. Actual provider version parity, process state restore, live streaming and distributed cancellation require separate integration evidence.
