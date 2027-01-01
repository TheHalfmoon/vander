# R041 local guest terminal preview

The existing Firecracker development worker validates each synthetic PTY response and commits it to the operation journal while the job runs. A trusted operator opens `TerminalGateway(vm, edge_database, operation_id)` after launch, enrolls the job actor with `gateway.enroll(vm.owner, box, actor_id)`, and passes the returned workload and single-use viewer to `TerminalPreview(gateway, workload, viewer, after=0)` as a context manager. Input and resize stay on the authenticated control client. The terminal reader opens no guest socket. The isolated Bubblewrap proof helper receives only a one-use grant and challenge.

Each pull waits outside locks between 25 ms polls. Before releasing a record the broker checks actor, scopes, owner, lease, job state, box revision, VM identity and lifecycle, task restrictions, session and expiry. It holds the control writer transaction through the edge quota and audit commit. These databases have separate commits. A crash can charge a frame before delivery. Resuming from an older cursor charges replayed frames again.

The consumer pulls one stdout record of at most 16 bytes at a time. The guest continues independently within its fixed input limits. The broker accepts at most 25 stdout records plus one exit or timeout within a 4096-character journal and rejects changes to the observed prefix. It keeps no per-reader output queue. On exhaustion read `flow.exit_code` for 0 or 124. Save the operation ID and `flow.cursor` together. Disconnect or `flow.cancel()` discards the viewer. Re-enroll on the same broker and operation and pass the saved count as `after`. Job cancellation, revocation or loss of authorization denies subsequent delivery. The operator can use `gateway.select(next_operation_id)` once all viewers disconnect. Restart loses the live binding.

Run `python3 -B -m unittest -v edge.test_stream` as an ordinary Linux user with Bubblewrap, delegated systemd scopes, KVM and `VANDER_CELL_ASSETS` set to the provisioned development fixture. Check that both cell tests execute. The local run passed all 11 tests, including guest output before job completion, reconnect and resize, cancellation, quota exhaustion and cross-actor denial.

This qualifies an in-process development reader for the fixed synthetic PTY only. General application streaming, public transport, distributed revocation, independent production isolation and production readiness remain unverified.

## Dedicated one-use grant drill

    systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m edge.guest_grant

With the same assets, this separate drill opens a private guest socket to a pinned disposable VM. It spends a synthetic preview grant before sending the 64 hex digits to guest PID 1 for an echo. It checks owner mismatch, expiration, replay and revocation, records outcomes, reaps the process and checks the report and regular fixture files for literal canaries. This VM has no save or export operation. This demonstrates a bounded guest exchange only. Usable application secrets, memory erasure, encoded leakage checks, production authentication and a secret-aware snapshot policy remain open.
