# Operator handoff

## Lab API

Serve only on 127.0.0.1, never behind a proxy or on a shared workstation. Host and Origin checks supplement bearer authentication. The 24 connection slots, five-second socket inactivity timeout and global 600 API requests/minute protect a small fixture. No user quotas or disk ceiling. Stop on database growth, anomalous audit rows or clock changes. Deny previews, terminal, environment/secret injection, arbitrary commands, downloads from the internet, real payments and remote sessions. Even Linux mode only processes data with a fixed program.

Use the [wire types](../docs/vander/api.json) with Authorization Bearer, JSON and a unique Idempotency-Key per mutation. Replay the identical request on ambiguous failure. Key material returns once. Send quoted If-Match lifecycle revision on file writes, commands, pause, resume and fork. Refetch after conflicts. GET /openapi.json serves the design. The implementation subset differs as follows.

|Route under /v1|Behavior|
|---|---|
|POST keys, DELETE keys/{id}|Owner only. One task and 60–86400 seconds. No SSO or MFA.|
|POST sandboxes, GET sandboxes, GET or DELETE sandboxes/{id}|python-v1, task bound, TTL and integer micro-USD cap. Stop with stop scope.|
|PUT or GET sandboxes/{id}/files|Relative ASCII segments. Up to 64 UTF-8 texts, 64 KiB each. Query path for reads.|
|POST sandboxes/{id}/commands|echo, pwd, cat, exact Python hello and one simulated offline pip request. run plus files for file consumers.|
|POST sandboxes/{id}/pause, resume, fork|Explicit resume. Fork copies text into an independent hold. No memory image.|
|GET operations/{id}, operations/{id}/events|Synchronous completion behind 202. Buffered SSE, after cursor. Events require read, run and files. Deleted on termination.|
|POST operations/{id}/cancel, preview|Already complete or disabled. No background cancellation.|
|GET balance, sandboxes/{id}/usage, tasks/{task}/receipt|Task gross available, simulated usage and versioned net receipt after all attempts close.|

Control uses SQLite immediate transactions or PostgreSQL 18 with psycopg 3.3.3 and a cell-wide transaction advisory lock. Keep PostgreSQL in an isolated lab using a dedicated empty database and private Unix socket. VANDER_DB accepts a postgresql URI. Schema bootstrap is idempotent. No cross-version migration. Fixed commands can block every writer for the timeout. Retain Python and dependency-free browser JS until real measurements support ADR 5. No privileged rewrite or parity claim.

## Operator actions

Run `python -B -m control.operator` with the same private environment and tariff. For custom pricing pass the matching --prices FILE before the subcommand. File/database access confers full authority. Subcommands

- `provision task2 project2 agent2 org2 500000` creates a task and initializes missing parents. Existing ancestor caps remain in force. `grant project2 task2 observer REQUEST_ID` prints a 15-minute secret once to a private terminal. Roles observer, developer and lead are scope presets. Never log output.
- `limit project/project2 300000` changes an ancestor ceiling (task and sandbox caps are immutable) without invalidating committed spend or reservations. Startup --cap seeds new budgets only. --prices takes JSON matching control/store.py DEFAULT, pinned for the database lifetime. A refund corrects net receipts without reopening gross spending headroom. No stored-byte charges or external credit. Each command simulates 500000 CPU µs and 4096 MiB for one second. Idle for 150 seconds or UTC rollover releases reservations, expiration ends work. A sweep runs during requests and about every five seconds in the server.
- `notify 9800` sends one queued event to a trusted local collector at /v1/audit. Set VANDER_HOOK_SECRET to an independent random 32+ character value. Verify X-Vander-Signature with constant-time comparison to hex HMAC-SHA256 of raw body, deduplicate by id before acknowledging 2xx. Retry manually on failure. No ordering guarantee.
- For incidents isolate and stop the listener, run `drain` to terminate workspaces and revoke all keys, rotate secrets, preserve protected audit evidence and reconcile a detached [backup](../distribution/README.md) before restart. Never reuse pre-incident credentials. Logical deletion leaves metadata, journal, backups and potential disk remnants. Use disposable encrypted storage. Independent review required before production.

## Reproduce

Run from root with Python optimization disabled, no VANDER_TEST_DB, Node 24. UI requires Playwright Python 1.64.1 and local Edge. Linux checks require unprivileged Ubuntu with bubblewrap and delegated namespaces, PostgreSQL via postgresql-common and psycopg. Use no live credentials.

```sh
python -B docs/vander/verify.py
python -B docs/vander/corruption.py
python -B -m unittest control.test_service control.test_operator runtime.test_runtime supply.origin_test builds.test_policy interactive.test_session economics.test_optimize distribution.test_release migration.test_adapter commercial.test_adapter snapshots.test_store
python -B -m unittest discover -s clients
node --test clients/sdk.test.ts
python -B -m control.accept --ui
python -B -m interactive.browser_check
sh control/postgres.sh
python3 -B -m control.bench_linux
python3 -B -m runtime.host
```

[Raw Linux samples](linux.json) cover 100 serial launches after probes and SDK warmup, including namespace, interpreter, temporary file and exit. Nearest rank in microseconds. Child CPU and block counters are OS-reported deltas, peak RSS includes previous children. Nested child accounting can be incomplete. No network workload, saturation or VM timings. Use --linux-fixture only on a disposable lab with trusted data. [Host criteria](../docs/vander/bench.md) still apply.

## Contention decision

On an i5-13420H, 8 physical cores, Windows, Python 3.14.7, run `python -B engineering/load.py` with and without --fifo. Each cohort uses 100 synthetic workspaces, one create, three pwd commands and termination apiece. Database reopens each transaction. Both cohorts reconcile 3,700 micro-USD in the final receipt. Raw pairs in [default](load.json) and [FIFO](fifo.json) are elapsed and acquisition including connection in microseconds. Percentiles use nearest rank.

|Workers / order|Requests/s|p50 ms|p95 ms|p99 ms|Growth bytes|
|---|---:|---:|---:|---:|---:|
|1 default|74.67|12.612|19.310|28.311|503808|
|8 default|73.19|12.965|292.873|2663.074|507904|
|1 FIFO|76.82|12.264|17.621|25.324|512000|
|8 FIFO|68.26|115.472|139.374|147.451|520192|

One paired run only, OS and filesystem noise uncontrolled. Eight-worker p99 acquisition fell from 2649.959 to 132.974 ms, while throughput dropped 6.7% and median latency rose substantially. Keep FIFO experimental and off by default. Roll back by omitting the argument. No ADR 5 promotion. These results exclude HTTP and real VM work. Use short histories. The receipt query batches attempts and the sweeper selects only due rows using partial indexes. Current-day totals still scale with journal length.
