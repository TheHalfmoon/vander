# R071 · Python SDK compatibility

The [bridge](../../migration/sdk_live.py) and [isolated client](../../migration/sdk_capture.py)
exercised the [pinned packages](../../migration/sdk-lock.json) against a running
Vander loopback controller and real Firecracker development guests. Each provider
has its own temporary database and credentials. A pipe connects intercepted SDK
transports in a separate Bubblewrap network namespace to a parent that checks
each expected request before making a Vander HTTP call. Only the parent holds
the Vander credential. No provider connection, identity or customer data was
used. No external listening endpoint is installed.

## Compatibility matrix

**SDK** denotes a method from the pinned generated client driving a live
Vander operation via the bridge. **Wire** denotes a hand-built contract request
over the pinned client's HTTPX session. **Native** denotes a Vander call made
directly by the parent. Response metadata and process identifiers used for
translation are synthetic. These results cover the fixed sequence below.

| Workflow | E2B Python 2.68.1 | Daytona API 0.190.0 |
|---|---|---|
| Authentication | SDK X-API-Key fixture, parsed HTTP 401 after Vander revocation | SDK Bearer fixture, typed UnauthorizedException after revocation |
| Create and repeated create | SDK private sandbox, identical ID on retry | SDK private sandbox, identical ID on retry |
| Upload and download | Wire GET and octet-stream POST on /files, pinned iter_io_chunks helper | SDK ToolboxApi upload and download, intercepted before multipart encoding |
| Fixed guest calculation | Wire process.Process/Start with Connect JSON envelopes | SDK execute_command_deprecated and typed result |
| Live output | Wire response frames decoded through HTTPX while pending | SDK session creation, asynchronous command and unbuffered follow logs through urllib3 |
| In-flight cancellation | Wire SendSignal mapped to a Vander cancellation | SDK delete_session_deprecated mapped to cancellation of the sole active operation |
| Pause and resume | SDK pause and resume, prior result retained | SDK stop and start translated to pause and resume, prior result retained |
| Fork | SDK fork after native parent pause, guest state and divergent writes checked | Unsupported |
| Termination | SDK delete for parent and child | SDK delete |
| Accounting and cleanup | Native final inventory, holds and task receipt | Native final inventory, holds and task receipt |
| Customer validation | Open | Open |

## What the tests establish

Both uploads store the exact UTF-8 array [-3, 4, 7] under data.json. The guest
returns sum 8, count 3, extrema -3 and 7, sequence 1. The parent retries file,
command and cancellation operations with identical Vander idempotency keys.
It checks the first two stdout records before cancellation. The guest emits
“tty ready” and then “21” after the parent sends the fixed sum input. Both
records arrive while the operation is pending. The client requests cancellation
before the job finishes. Vander reports CANCELLED, emits one terminal cancelled
record and replays that record from cursor 2. Both profiles retain the prior
calculation after a VM pause and resume. A separate Linux queue test covers
pre-dispatch cancellation only.

The generated Daytona Toolbox methods are deprecated in this wheel. The
generated E2B lifecycle client supplies its authenticated HTTPX session.
The E2B process messages and stream parser are adapter code. The high-level
E2B envd stack needs protobuf-py, connectrpc and pyqwest outside this cache.
Its orchestration, binary RPC codec, actual envd credentials and protocol
negotiation remain unverified. Neither profile implements arbitrary commands,
general file access, provider billing, remote session semantics or automatic
network retry. Session deletion and SIGKILL requests terminate the fixed PTY
operation only. The synthetic python-v1 label selects a summary-v1 guest with
a 45-second lifetime. The E2B memory and timeout differences in the
[V7 matrix](../v7/compatibility.md) still apply.

## Reproduce

Use a private Linux checkout, a verified offline SDK cache, Bubblewrap and
the trusted KVM assets from the V7 procedure. Run as a normal Ubuntu user.

    export VANDER_CELL_ASSETS=/absolute/path/to/assets
    python3 -B -m migration.sdk_live /absolute/path/to/sdk7 --assets "$VANDER_CELL_ASSETS" --guest-wire
    python3 -B -m unittest migration.test_sdk migration.test_sdk_live migration.test_adapter
    python3 -B -m migration.sdk_check /absolute/path/to/sdk7

The guest workflow passed twice in WSL2. All 16 controls passed with no
skips on the final run, including wrong profile, substituted sandbox,
changed command, duplicate JSON field, missing assets and oversized request.
The separate synthetic lifecycle replay also passed. Keep broader SDK
compatibility and production release on HOLD.
