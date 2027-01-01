# R045 Â· Live input for the trusted development terminal

Use the built-in SQLite worker under an unprivileged Linux account with
Python 3.11+, bubblewrap and the existing `linux-dev` configuration. The fixed
guest accepts only `sum`, `count` and `quit`. It operates on 3, 7 and 11.
There is no shell, raw keystroke forwarding or user program. The interactive
path excludes PostgreSQL, hosted dispatch, external workers, witness execution,
simulation, persistent sleep and alternative service profiles. This exercise cannot qualify
untrusted execution.

## Firecracker development

On an ordinary firecracker-dev SQLite cell the same endpoint opens a kernel PTY on the selected summary guest. Use the guest source, SBOM and bootstrap pins from the same revision. The fixed guest service retains the master and slave and processes only bounded input over vsock. Controller scope, submitting credential and job lease are checked for each delivery. No active operation can cross an API pause or fork. An uncertain exchange fences the VM instead of replaying input. The single SQLite writer can wait up to the two-second channel deadline during delivery. Use the existing Linux configuration above for the namespace worker only.

Run control.test_microvm.Journey.test_guest_tty with VANDER_CELL_ASSETS. The VM emits one ready frame, then one result per accepted input. A clean quit emits bye and an exit frame. The following example uses the Linux namespace worker, which additionally emits a prompt.

## Start and reconnect

Use the same scoped credential throughout. It needs read, run and files.
The existing task-level stop authority can cancel a job. With a configured
Python client and ready sandbox, the following round trip changes the PTY
size and reads guest output after closing the original stream.

```python
oid = client.start(box, ["pty-demo", "live"], timeout_s=10)["id"]
stream = client.events(oid)
assert next(stream)["data"] == "tty ready\n"
prompt = next(stream)
stream.close()
client.terminal(oid, rows=37, cols=103)
client.terminal(oid, input="sum")
client.terminal(oid, input="quit")
for frame in client.events(oid, after=prompt["seq"]):
    print(frame["channel"], frame["data"], frame["exit_code"])
```

The service clamps the requested duration to the worker policy, which defaults
to three seconds. A disconnect leaves the guest waiting until its deadline.
Use `client.cancel(oid)` for an explicit stop. The guest reads its own kernel
window size after the worker sets it. Expect `size 37x103`, `21`, `closed`
and exit code 0, with prompts between replies.

## Protocol and failure semantics

Send a POST to `/v1/operations/{id}/terminal` with a bearer credential,
JSON content type and a fresh Idempotency-Key. A body contains either
`{"input":"count"}` or `{"rows":37,"cols":103}`. Dimensions are integers
from 1 through 500. The operation accepts 16 resizes and seven calculations,
plus one final quit. Reuse the same key and identical body after a lost
response. A conflicting replay returns 409.

The 200 response contains the operation ID and one-based acceptance sequence
in `id` and `seq`. It acknowledges an enqueued action. Cancellation, timeout,
credential loss or a worker failure may prevent delivery. Watch the separate
output sequence via `GET /v1/operations/{id}/events?after=N` and retain the
last complete event cursor. The worker writes one bounded packet per guest
prompt under the SQLite transaction that checks its launched lease and
credential. The service removes queued inputs when the job leaves the active
states. A failed worker cannot resume an ambiguous PTY write.

Only the submitting credential can send input or read session output. Revocation
or expiry rejects subsequent authorization checks, stops the stream and fences
the worker. Already transmitted bytes may remain in flight. Cancellation ends
with a cancelled frame and a guest timeout ends with code 124. After sandbox
termination or expiry of the configured retention period measured from the job
deadline, replay returns HTTP 410. Operation status remains available.

## Verification

Run `VANDER_PTY_EXPIRY=1 python3 -B -m unittest -v control.test_terminal`
on the supported Linux profile. This exercises loopback HTTP, the Python SDK,
the kernel PTY, rejection of malformed and excess input, same-task credential
isolation, cancellation, revocation, deadline enforcement, cursor replay,
retention and release of the sandbox hold. Run `python3 -B -m unittest
runner.test_worker` for scripted worker regression coverage.
Run python3 -B engineering/v7/terminal.py with Node 24 on PATH. MCP opened the PTY, CLI read output, Python resized and TypeScript wrote and resumed. Four inputs, one retry and ten ordered frames passed. Review exposed a broken journey fixture signature and missing backup import. The fixed six journey outcomes and standalone backup passed.

## Firecracker development profile

On the ordinary single-writer cell, supply --assets ABSOLUTE_ASSETS to engineering/v7/terminal.py. Use VANDER_CELL_ASSETS and control.test_microvm.Journey.test_guest_tty for the actor, deadline and revocation tests. The trusted summary VM opens devpts and handles one fixed operation at a time. The controller rechecks ownership before bounded vsock delivery. Do not expose this profile to untrusted users. See [browser](console.md) for the separate Edge path.

At e80546bb558b7fbbfbeb86a978404b2a077eaa11 the same four clients shared one operation per backend. Six Firecracker frames and ten namespace frames preserved order, retry and reconnect. All four agreed on cancellation and timeout, including CLI exit codes 130 and 124, HTTP 410 after stop and 401 after key revocation. A receipt named the sandbox with no hold left. Termination clears live terminal frames atomically. Startup also clears stale terminal frames on legacy terminated rows. This change does not purge offline backups. The independent migration reproduction is in [review](return-panel.md).
