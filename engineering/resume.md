# Vander · second engineering delivery

[PR 3](https://github.com/TheHalfmoon/vander/pull/3) stacks codex/vander-product-completion-v2 on [PR 2](https://github.com/TheHalfmoon/vander/pull/2) and [PR 1](https://github.com/TheHalfmoon/vander/pull/1). The reviewed implementation is [74768466e3db4a2665524beaeaffc66c83bb8cfb](https://github.com/TheHalfmoon/vander/commit/74768466e3db4a2665524beaeaffc66c83bb8cfb). This record and the [seven-panel review](review-v2.md) are outside the release bundle.

**Conditional GO for private development with trusted synthetic data.** Keep external traffic, live payment collection, arbitrary guest execution and customer onboarding disabled. [Run a measured task](v2.md) or use the [bilingual console](../web/index.html) via the loopback server.

## Founder comparison

|Measure|PR 2|PR 3|
|---|---|---|
|Original 71 groups|20 verified, 41 partial, 10 blocked/deferred|Same acceptance counts. Stronger partial implementation.|
|Added, local scope only|—|10 verified checks, tracked separately|
|Work orders|W00 accepted|W00 accepted, W01–W19 open|
|Named test executions|87|139 including 22 database repeats|
|Execution|Simulation and namespace fixture|Optional Linux commands on uploaded data, live SSE and wait4 samples|
|Control|Synchronous command transaction|Durable queue, lease, stop acknowledgement, bounded admission and revocation|
|Developer experience|Local console and clients|Arabic and English fork, file tree, receipts, samples, retry recovery and SDK extensions|
|Operations|SQLite recovery|Restricted PostgreSQL login tests, offline update rehearsal, browser consent viewer|
|Economics|48 infrastructure cases|Same base plus 24 support sensitivities and receipt-to-trial import|

[Register](register.csv) covers 81 items with owners, current evidence, dependencies, missing work and acceptance. A covers a verified local or prior planning deliverable. B means limited test evidence, C partial, D simulated, E interface only at the required production boundary, F missing or deferred and G external. Of the original ten blocked or deferred items, R031, R040, R041 and R069 are engineering or prioritization gaps. R025, R063, R065, R067, R068 and R070 require hardware, customer evidence, regional authorization or approval. Partial rows can also depend on outside resources. [Order definitions](../docs/vander/orders.md) remain authoritative. Prior [coverage](coverage.md) describes PR 2.

## Reproduce from a clean branch

See [prerequisites](v2.md), [bundle procedure](../distribution/README.md) and [host evidence](../supply/hardware.md). Use normal assertions, a trusted clean environment with no preconfigured test DSNs, Python 3.14.7 on Windows, Node 24.19.0, Playwright with Edge, cryptography with Ed25519 support and Ubuntu WSL2 with Python 3.14.4, bubblewrap 0.11.1, PostgreSQL 18.7 and psycopg 3.3.3. WSL commands below assume the pinned psycopg dependency is available on the Python import path. Pure wheel SHA-256 f96525a72bcfade6584ab17e89de415ff360748c766f0106959144dcbb38c698.

```sh
git rev-parse HEAD
git status --short
python -B docs/vander/verify.py
python -B docs/vander/corruption.py
python -B -m unittest control.test_service control.test_operator runtime.test_runtime supply.origin_test builds.test_policy interactive.test_session economics.test_optimize distribution.test_release migration.test_adapter commercial.test_adapter snapshots.test_store control.test_team byoc.test_operator commercial.test_handoff
python -B -m unittest discover -s clients
node --test clients/sdk.test.ts
python -X utf8 -B -m control.accept --ui
python -X utf8 -B -m interactive.browser_check
python -X utf8 -B -m interactive.live_check
wsl -d Ubuntu --exec sh control/postgres.sh
wsl -d Ubuntu --exec sh control/pg_measure.sh
wsl -d Ubuntu --exec env VANDER_REUSE_TEST=1 sh control/pg_measure.sh
wsl -d Ubuntu --exec python3 -B -m unittest runtime.test_firecracker runner.test_worker control.test_measured
python -X utf8 -B -m control.cross
wsl -d Ubuntu --exec python3 -B -m control.bench_linux
```

Clean-checkout result at the implementation SHA was 8 W00, 75 component, 9 Python client, 5 Node and 20 Linux cases, 117 distinct. PostgreSQL repeated 10 base and 6 measured cases with each of two connection policies for 22 repeats. Total 139 passed, zero failed and zero skipped in this selection. An earlier Windows-only runtime run skipped Linux peer credentials, subsequently exercised on Linux. Excludes duplicate reviewers, standalone browser and SDK journeys, five privilege denials, reconnect probe, negative controls, hardware rejection and nested W00. Reconnect means closing the client connection and opening another. No actual database outage test. WSL preflight exited 2, KVM errno 13, no writable delegation, unapproved physical profile and no Firecracker or jailer. No VM test entered.

## Measured limits

[Raw benchmark](measured.json) and [driver](measure.py) document 60 single-client tasks, 20 per profile, zero failed receipts or residual holds. At the experimental price, aggregate shadow debits were 69, 45 and 52 micro-USD. The amounts are neither costs nor collected revenue. Command timing includes SDK, HTTP, execution and delivery. No claim of causal improvement from a single paired run.

|Backend|Tasks/s|Stream p50/p95/p99 ms|Create p95 ms|Resume p95 ms|
|---|---:|---|---:|---:|
|SQLite|5.806|132.834 / 182.926 / 184.758|5.024|7.794|
|PostgreSQL|1.673|262.435 / 328.429 / 331.837|51.633|68.876|
|PostgreSQL reuse|2.924|180.152 / 216.783 / 224.745|37.210|35.200|

Reuse improved observed throughput by 74.8%. Keep opt-in. Bootstrap role, small task population and no soak or saturation data limit generalization. The [100 process runs](quick.json) measured wall p50/95/99 of 45.816/60.420/66.984 ms and p95 CPU 15.424 ms with p95 RSS 11,044 KiB. Different workload from the prior 111.879 ms fixture. Create and resume above are control state changes, never VM boot or memory restore.

## Ten release decisions and next executable work

All ten remain HOLD. Continue the implementation in isolated profiles.

|Gate|Next acceptance dependency|
|---|---|
|Engineering|W03 remove global serialization under contention. Test per-task claim locks, disk retention and audited recovery for quarantined work.|
|Functional|Integrate guest process and terminal lifecycle, secure files, package policy, real desktop, browser persistence and guest-backed snapshots.|
|Security|Qualify isolation, role separation, MFA, network policy, secrets, erasure, independent stop and outside assessment.|
|Runtime|Run python3 -B -m runtime.qualification unprivileged on an approved host. Verify signed images and jailer before allowing a separate transport change.|
|Performance|Run the [VM cohorts](../docs/vander/bench.md), independent metering, concurrency, recovery and endurance tests.|
|Economics|Observed demand, provider settlement and matched per-success costs must clear 30% contribution.|
|Self-hosted|Qualify signed offline dependencies, restore with deletion history, IAM integration and PostgreSQL recovery.|
|BYOC|Provision only after authorization. Require scoped IAM, provider validation, immutable audit and real upgrade rollback.|
|Customer pilot|Require W17, independent approval, operational staffing and a genuine processor sandbox.|
|Commercial|Require W18, sustained availability evidence, jurisdictional clearance and explicit launch authorization.|

Prioritize self-hosted support before managed BYOC, then enterprise capabilities. Keep shared cloud and regional expansion behind demand and isolation evidence. [Sensitivity analysis](../economics/README.md) retains 55.82% modeled license margin, 37.48% managed at two support hours, −36.10% at six and 23.79% best physical-host scenario. At 50% assumed labor savings, $500 monthly automation breaks even at 19, 10 or 4 accounts with one, two or six initial support hours. No measured support savings. No paid service, real payment, public deployment or customer outreach occurred.
