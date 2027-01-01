# Linux command termination witness

This opt-in development path uses a dedicated supervisor for one claim. Run the
controller without an in-process worker for that queue. Start a fresh
`python3 -B -m control.witness` from a trusted checkout for each dispatch.
Provision its stdin from a trusted operator pipe. Supply one JSON object with
`database` (the service connection), `claimant` (the restricted PostgreSQL
login for the chosen project), and `key` (hex of 32 raw Ed25519 private bytes).
Omit `claimant` for standalone SQLite. Close stdin after writing. Keep all
credentials out of command arguments, logs and artifacts. The controller pins
the corresponding raw public key separately. Use the default development
limits and tariff.

The supervisor claims once through the dispatcher. Only the transaction that
changes the matching lease from running to launched can enter the spawn
callback. Before launching, the supervisor checks the grant again. It runs the
allowlisted Linux worker in another interpreter with a minimal environment and
private pipes. The worker receives only its input, scratch path and cancellation
responses. The supervisor relays output and checks cancellation against the
current grant. The supervisor owns the unique temporary parent directory so
a worker crash cannot prevent cleanup of staged files while it survives.

Linux child subreaping makes the supervisor adopt orphaned descendants even
across new sessions. It waits for the runner, collects adopted children until
the kernel reports ECHILD, and rechecks emptiness under the task lock. A
timeout or a missing PID cannot authorize recovery. A worker that disappears
leaves the hold in place. After the deadline, the supervisor verifies the
original task, box, operation, lease and deadline, quarantines the job if
needed and atomically writes signed evidence and its outbox event. Only then
does it return the proof on stdout.

The operator passes `result["proof"]` to
`Recovery(service, pinned_public_key).accept(result["operation"], proof)`
when a proof is present. After a lost response, invoke a fresh supervisor
with `database`, the same `key`, and `recover` set to the operation ID.
It can return a fresh proof only after verifying a previous signature over
the same binding with its original observation time and confirming that the
launch remains quarantined. An accepted receipt is replayable through
`Recovery.accept` with its original proof.

If the supervisor dies before committing evidence, quarantine remains until
a separate trusted operator establishes termination. A replacement supervisor
cannot attest to the old process tree from database state alone. The operator
must also check that launch's scratch directory. This local model assumes a
trusted Linux account, host, clock, controller and monotonic database history.
Host compromise, hostile same-account code, rollback of the database, external
launchers and physical host independence are outside this test.

## Verification

Run from the checkout as an unprivileged Linux user with Bubblewrap.

```sh
VANDER_RECOVERY_LINUX=1 python3 -B -m unittest -v control.test_witness control.test_recovery runner.test_worker
```

The tests kill a real runner with a live workload, verify descendant reaping
and scratch cleanup, reopen the controller, reject invalid or missing
evidence, and check one release with no financial settlement. The standalone
test advances the clock to exercise stale evidence. The PostgreSQL 18 drill
in `engineering/v7/pg.py` also exercises controller loss and generation
rotation against a running scoped worker.
