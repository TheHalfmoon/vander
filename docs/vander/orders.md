# Work orders and acceptance matrix

Each order inherits the contract below. Estimates are engineer-days. V labels group features, dependencies determine order. All paths and commands are proposed except W00, W02 preflight and W16. Run from repository root.

1. Check predecessor evidence and prerequisites. Reuse the [source decision](sources.md) for each dependency, no third-party import before W01. New control surfaces implement [wire](api.json) and [state and storage](architecture.md) contracts. Schema changes are limited to named steps and listed migration files.
2. Add the specified fixture first, observe the expected failure before implementing the sequence, then run the named check and W00. Use synthetic tenants, offline inputs, zero incremental spend, no secrets or external messages. Real infrastructure and customer steps require separate release authorization.
3. Done means the owner files the tested SHA, profile, commands, raw fixture output, telemetry, cost, rollback rehearsal and independent sign-off against every mapped check. A blocked prerequisite leaves the order blocked. W00 checks the planning package only. Its delivery and review rows record release obligations, never prerequisites for local replay. A later engineering order must attach the corresponding implementation evidence. For each proposed Go check create the named Test function in the listed _test.go file of every selected package. Run with -v -count=1, require RUN and PASS for the named test in each package and reject skipped, cached, empty and no-test results. Inject the specified defect, observe failure, remove the mutation and rerun. For Node require a nonzero passing test count and the same negative control. For Python fixtures require explicit assertions. Apply numbered migrations only when their prerequisites are present. Keep parallel DDL independent and test a clean ordered install and forward recovery before integration.

## Dependency graph

```mermaid
flowchart LR
  W00 --> W01
  W00 --> W02
  W00 --> W03
  W01 --> W04
  W02 --> W04
  W03 --> W04
  W08 --> W04
  W03 --> W05
  W04 --> W06
  W05 --> W06
  W06 --> W07
  W01 --> W08
  W02 --> W08
  W03 --> W08
  W03 --> W09
  W07 --> W10
  W08 --> W10
  W09 --> W10
  W16 --> W10
  W17 --> W10
  W07 --> W11
  W08 --> W11
  W09 --> W11
  W07 --> W12
  W08 --> W12
  W07 --> W13
  W08 --> W13
  W07 --> W14
  W08 --> W14
  W16 --> W14
  W08 --> W15
  W09 --> W15
  W13 --> W15
  W00 --> W16
  W07 --> W17
  W08 --> W17
  W09 --> W17
  W10 --> W18
  W14 --> W18
  W17 --> W18
  W09 --> W19
  W01 --> W19
```

## W00

**Reproduce the planning baseline** · V0 · QA · 0.5–1 days

Depends on none. Establish a reproducible, public-safe baseline.

- Start with clean tree, Python 3.11+ and Node 22.18+ LTS or 24+.
- Paths `docs/vander/verify.py`
- Read README, verify manifest and references, run both clients and evaluator, classify outstanding gates.
- Run `python -B docs/vander/verify.py`
- Clean checkout and altered-copy fixture → clean passes, altered bytes fail.
- Capture check count, hash, SHA.
- Unexpected diff or missing interpreter → preserve evidence, restore clean checkout.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R001|Public repository identity, baseline, branch, conventions and preservation|recorded|[README.md](README.md)|Recheck remote against recorded main and inspect diff|
|R002|Scoped disk ownership, zero spend and no live deployment|recorded|[README.md](README.md)|Validate execution boundary and run inventory|
|R003|Founder decision, English handoff and Arabic summary|recorded|[README.md](README.md)|Locate decisions, risks and next action without chat|
|R004|Dependency graph, estimates, per-order inputs and acceptance|recorded|[orders.md](orders.md)|Resolve all dependency and requirement links|
|R005|Schema, IDs, omissions, links, cost and dashboard validators|recorded|[verify.py](verify.py)|Corrupt controlled copies and reject drift|
|R006|Standalone bilingual filters, evidence, risks, prices and next steps|recorded|[dashboard.html](dashboard.html)|Regenerate offline and test language switch|
|R007|Clean checkout, bootstrap, offline route and first task|recorded|[handoff.md](handoff.md)|Fresh reader runs W00|
|R008|Frozen independent reviews, conflicts, fixes and retests|gate|[review.md](review.md)|Bind decision to commit and identify post-review diff|
|R009|Trace counts and four readiness decisions|gate|[review.md](review.md)|Compare totals and hold evidence|
|R010|Checkpoint publication, PR, SHA, tree, manifest and verified cleanup|gate|[README.md](README.md)|Remote readback and inventory receipt before exact removal|

## W01

**Approve a source and brand inventory** · V1 · Supply · 3–5 days

Depends on [W00](#w00). Avoid inheriting unverifiable artifacts or terms.

- Start with sources.md, candidate artifact digests.
- Paths `supply/components.lock.json`, `supply/origin_test.py`, `supply/launch-review.md`
- Supply and Security by day 10 inspect the exact release and every direct start, build, restore and proxy wake path for enforced hooks, isolated listeners, telemetry disablement, artifact SBOM, brand and independent stop placement. Record evidence per path. Unknown or bypass selects stock and repeats W01–02 before boot. This static screen cannot pass W06 or W17.
- Run `python -B supply/origin_test.py`
- Unknown VMM digest, missing hook or direct wake → reject before installation.
- Capture source and notice digests.
- Unknown provenance → select stock or halt installation.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R011|Nightona ancestry, maturity, version and commit differences|recorded|[sources.md](sources.md)|Compare tag merge base and rename history|
|R012|Dashboard, CLI, API, auth, organization and preview path|recorded|[rea.md](rea.md)|Follow mutation to guarded API and proxy tests|
|R013|Python, TypeScript, Java and Ruby user paths|recorded|[sources.md](sources.md)|Resolve wrappers, generated clients and tests|
|R014|Runner, jobs, snapshots, hosted services, deployment and docs|recorded|[rea.md](rea.md)|Verify refusal, compose images and upstream names|
|R015|E2B license, Embed topology and Linux prerequisites|recorded|[rea.md](rea.md)|Resolve runtime and nested licenses and deployment limits|
|R016|E2B SDKs, API, scheduler and placement|recorded|[sources.md](sources.md)|Trace duplicate create through gRPC admission|
|R017|Orchestrator, Firecracker, envd, network and cgroups|recorded|[rea.md](rea.md)|Inspect launch, control boundary and guest start|
|R018|Templates, storage, pause, resume, checkpoint and multi-host limits|recorded|[rea.md](rea.md)|Check refusal tests, storage modes and pinned gaps|
|R019|Compare Firecracker, Kata, gVisor and Cloud Hypervisor|recorded|[sources.md](sources.md)|Verify canonical paths and VMM trade-offs|
|R020|Evaluate containerd, BuildKit and Cilium|recorded|[sources.md](sources.md)|Inspect OCI and policy boundaries|
|R021|Evaluate OpenMeter, Lago, Playwright and noVNC|recorded|[sources.md](sources.md)|Verify event, billing, browser and viewer boundaries|
|R022|Optional integrations, identity ambiguity and independent alternatives|recorded|[product.md](product.md)|Ensure no critical dependency or private identifier in public materials|
|R023|Exact component SBOM, rights by use, grants, marks, notices and source offers|gate|[rea.md](rea.md)|Approve artifact digests and per-file rights before import|
|R024|Package, domain, secret, telemetry and migration map|planned|[rea.md](rea.md)|Canary version pair, no upstream leakage|

## W02

**Qualify a disposable host** · V1 · Infra · 2–4 days

Depends on [W00](#w00). Separate hardware evidence from estimates.

- Start with dedicated authorized Linux, provider terms.
- Paths `qualification/host.md`
- Run host check, verify delegated controls and capacity, record signed profile and provider restrictions.
- Run `python3 -B docs/vander/bench.py host`
- Missing device rights → HOLD, eligible machine → API 12 and separately signed profile.
- Capture KVM version, free RAM, SMT.
- No access → continue synthetic tests only, leave host unchanged.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R025|KVM access, SKU, acceptable use and host selection|gate|[bench.md](bench.md)|Require unprivileged API 12 plus eligibility record|

## W03

**Give callers a scoped identity and recoverable create operation** · V1 · Control · 4–6 days

Depends on [W00](#w00). Prevent cross-project and duplicate execution.

- Start with api.json, Go standard library for mocks. Driver integration after W01.
- Paths `go.mod`, `control/operations.go`, `control/operations_test.go`, `control/migrations/001_identity.sql`, `control/testdata/tenant.sql`, `go.sum`, `control/tenant.go`, `control/testdata/mock_hold.sql`, `control/mock_authorizer_test.go`
- Own go.mod first. Fake membership, seed org, project, owner, agent and task, resolve existing task. Migrate member, key, task, operation, outbox and sandbox after driver approval. Replay with fresh auth and redacted results and synchronous owner revocation without a scoped key. Add go.sum only after dependency clearance.
- Run `go test ./control -run TestOperation`
- Duplicate → one ID, foreign task → 404, changed body → 409, non-owner key issuance → 403, lost key response → no secret replay.
- Capture dedupe and scope denials.
- Orphan request → disable create and drain outbox on previous schema reader.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R026|Weighted choices, reversals and language parity protocol|recorded|[architecture.md](architecture.md)|Recompute scores and require comparable measurements|
|R027|PostgreSQL, service roles, state machine, failure boundaries and outbox|planned|[architecture.md](architecture.md)|Crash during operation and replay|
|R028|Versioned API, error codes, retries, timeouts and cancellation|planned|[api.json](api.json)|Validate operation and error examples|
|R029|Cloud key scope, role model, project and task ownership|planned|[product.md](product.md)|Reject cross-project resource access|

## W04

**Boot an isolated computer and reconcile its death** · V2 · Runtime · 7–12 days

Depends on [W01](#w01), [W02](#w02), [W03](#w03), [W08](#w08). Own one VM per authorized lifecycle.

- Start with approved cell and signed template.
- Paths `runtime/adapter.go`, `runtime/lifecycle_test.go`, `control/migrations/002_lease.sql`
- Bind Create/Inspect/Stop to lease and host rows, add prelaunch gate using synthetic grants, validate no-op, fence after lost ack.
- Run `go test ./runtime -run TestLifecycle`
- Lost ACK with VM running, claim crash and delayed start → recover launch_id once or fence without duplicate.
- Capture orphan count, epoch, start latency.
- Unknown running state → quarantine and revert adapter digest.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R030|Single-host placement, epochs, readiness and reconciliation|planned|[architecture.md](architecture.md)|Fence old boot and observe no duplicate start|
|R031|Rewrites including Rust, C, C++ and eBPF|deferred|[architecture.md](architecture.md)|Only after parity, bottleneck and payback tests|

## W05

**Authorize only affordable work** · V3 · Ledger · 6–10 days

Depends on [W03](#w03). Preserve the customer ceiling under contention.

- Start with isolated PG18, race.sql.
- Paths `ledger/reserve.sql`, `ledger/reserve_test.go`, `ledger/postings.sql`, `control/migrations/003_ledger.sql`, `ledger/authorizer.go`, `control/operations.go`, `control/reserve_integration_test.go`
- Implement Reserve(tx,task,epoch,amount,holdKey) inside W03 transaction. Implement budget, hold, usage, entry and posting schema. Lock ancestors, settle with cumulative events, close and refund once. Wire the Go authorizer into ReserveCreate with the caller transaction and test rollback through the control entry point.
- Run `go test ./control ./ledger -run TestCap -count=1`
- Mixed 200/240 sandbox ceilings on shared 250 task → one 140 hold. Test subminimum, changed key, closed replay, UTC rollover, refund and denial.
- Capture held, charged, waived, gap count.
- Deadlock → retry bounded, disable admission on invariant failure, never roll back journal.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R032|Task, sandbox, agent, project, organization, periods, prepaid and alerts|planned|[architecture.md](architecture.md)|Atomic cap at every ancestor under contention|
|R033|Immutable journal, refunds, settlement, precision and invoice|planned|[architecture.md](architecture.md)|Reconcile original, correction and held balances|
|R034|Concurrent reservations and duplicate debit feasibility|recorded|[race.sql](race.sql)|Replay 64 requests against disposable PostgreSQL|

## W06

**Enforce measured execution windows** · V3 · Infra · 6–10 days

Depends on [W04](#w04), [W05](#w05). Limit loss when control or clocks fail.

- Start with dedicated cgroup and separate stop agent.
- Paths `supervisor/watchdog.go`, `supervisor/watchdog_test.go`
- Persist highest grant, read counters and fsync WAL, enforce expiry independently, reconcile by boot and sequence.
- Run `go test ./supervisor -run TestGrantExpiry`
- Lost renewal and delayed spool → fenced by deadline, no extra customer debit.
- Capture overshoot µs, WAL lag, error.
- Clock regression → fence, restore prior signed supervisor only after drain.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R035|Synthetic overrun, missing event, clock regression, crash and retries|recorded|[tests.py](tests.py)|Run offline tests and inspect waiver|
|R036|Trusted CPU, RAM, stored bytes, durable events, watchdog and bounded exposure|gate|[architecture.md](architecture.md)|Measure with independent clock and kill proof|

## W07

**Save and resume a paid session** · V2 · Runtime · 5–9 days

Depends on [W06](#w06). Release memory without losing process state.

- Start with sealed storage, nonce process.
- Paths `runtime/sleep.go`, `runtime/sleep_test.go`, `control/migrations/004_snapshot.sql`
- Add snapshot and deletion rows, protect active jobs, freeze and persist, verify release, resume under new identity.
- Run `go test ./runtime -run TestSleep`
- Background lease, full disk and nonce restore → no premature sleep, no data loss on refusal, nonce retained.
- Capture release MiB, restore latency.
- Incompatible restore → block resume and offer authorized export.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R037|Smart Sleep, background leases, grace, memory and wake|planned|[architecture.md](architecture.md)|Freeze a protected task and validate saved nonce|
|R038|Storage fees, retention, snapshot compatibility and disposal|planned|[architecture.md](architecture.md)|Check TTL charge and incompatible manifests|

## W08

**Keep guest traffic and previews private** · V2 · Security · 6–9 days

Depends on [W01](#w01), [W02](#w02), [W03](#w03). Prevent access outside the task boundary.

- Start with approved host, private lab networks, mock origin, go.mod from W03 day-one bootstrap. Use local policy fixtures only until W04.
- Paths `edge/policy.go`, `edge/policy_test.go`, `edge/preboot.md`, `control/migrations/005_audit.sql`
- Before first boot attest jail, deny rules, isolated listeners and no route to direct backend. Mock preview grants. W17 binds and qualifies preview with actual runtime.
- Run `go test ./edge -run TestDeny`
- Missing jail, private bind or deny evidence → no boot. Mock private target or stale preview → denied.
- Capture denied flows and revoked sessions.
- Unexpected allow → disable network and previews, restore deny-only rules.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R039|Host hardening, least privilege, rate limits and tenant isolation|gate|[trust.md](trust.md)|Independent canary and identity checks|
|R040|Controlled internet, deny rules, metadata and private networks|planned|[trust.md](trust.md)|Mock policy service and verify deny cases|
|R041|Authenticated preview, secrets, environment and redaction|planned|[trust.md](trust.md)|Revoke while connected, check captured canaries|
|R042|Mining, spam, abuse, reputation, fraud, appeals and emergency shutdown|planned|[trust.md](trust.md)|Run incident and suspension tabletop|

## W09

**Complete one safe task from either client** · V4 · DX · 8–13 days

Depends on [W03](#w03). Minimize time to first verified outcome.

- Start with journey.json and mock service.
- Paths `clients/python/vander.py`, `clients/ts/index.ts`, `cmd/vander/main.go`, `console/src/App.tsx`, `clients/journey_test.go`, `clients/testdata/journey.json`
- Generate shared types, add file and event cursors, cancellation and finally cleanup, build CLI and five views against mock. Keep later V4 features disabled and create Go black-box harness that runs both clients with journey fixtures.
- Run `go test ./clients -run TestJourney`
- Exit, timeout, expired cursor → equivalent error mapping and eventual receipt.
- Capture first echo and cleanups.
- Interface drift → pin prior client and disable tool exposure.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R043|Personas, coding, app building, data, evaluation and RL segments|recorded|[product.md](product.md)|Tie success measures to proposed jobs|
|R044|Five-line quickstart, matching Python and TypeScript fixture and cleanup|recorded|[journey.json](journey.json)|Run both success and injected failure|
|R045|CLI, file, PTY, process, stream, exit, SDK and quota behavior|planned|[product.md](product.md)|Check terminal and cursor failure parity|
|R046|Python and Node templates, allowed packages, console, logs and MCP tools|planned|[product.md](product.md)|Inspect signed package and scoped tool calls|

## W10

**Test a controlled developer pilot** · V4 · Product · 5–8 days

Depends on [W07](#w07), [W08](#w08), [W09](#w09), [W16](#w16), [W17](#w17). Measure repeated value within fixed exposure.

- Start with release gates signed and new approval.
- Paths `pilot/protocol.md`, `pilot/rehearsal_test.go`
- Enable only W17-qualified Python profile. Verify consent and simulated credit, rehearse shutdown, invite five only if approved, record repeat use.
- Run `go test ./pilot -run TestRehearsal`
- Synthetic declined card, disputed debit and two projects → suspended fairly, no paid effects.
- Capture repeat users, completion, minutes of support.
- Abuse or breach → freeze intake, revoke pilot credentials and credit affected users.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R047|30/60/90 sequencing, staffing, contingency and pilot exclusions|planned|[README.md](README.md)|Check dependencies before inviting five developers|
|R048|Card-verified trials, consent, prepayment and fair suspension|gate|[trust.md](trust.md)|No payment before approval and processor tests|

## W11

**Hand off a browser or desktop session safely** · V5 · DX · 9–16 days

Depends on [W07](#w07), [W08](#w08), [W09](#w09). Delay sensitive capture until consent controls work.

- Start with consent review and separate VM.
- Paths `interactive/session.ts`, `interactive/session.test.ts`
- Wrap Playwright, screenshot and stream with session grant. Add consented viewer takeover and audit controls.
- Run `node --test interactive/session.test.ts`
- Revoked or expired viewer → no input or playback.
- Capture time to revoke, dropped frames.
- Recording without consent → terminate viewer, purge and disable.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R049|Chromium, Playwright, screenshots, sessions, streaming and recording|deferred|[product.md](product.md)|Start after browser demand and privacy approval|
|R050|Linux desktop, remote viewing, consent, takeover and audit|deferred|[trust.md](trust.md)|Require dedicated session and revocation tests|

## W12

**Fork a reproducible evaluation without sharing writes** · V5 · Runtime · 9–15 days

Depends on [W07](#w07), [W08](#w08). Prevent branch contamination and orphan charges.

- Start with secret-free sealed snapshot.
- Paths `runtime/fork.go`, `runtime/fork_test.go`, `control/migrations/006_edge.sql`
- Add edge/ref rows, reserve each child, create private overlays, replay fixed seed, sweep unreachable children.
- Run `go test ./runtime -run TestForkGC`
- Parent cancellation and divergent sibling files → neither leaks nor corrupts surviving branch.
- Capture orphan bytes, fork latency.
- Ref mismatch → freeze GC, rebuild from signed manifests.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R051|Fork, copy-on-write, reproducible seeds, parallel trials and GC|deferred|[architecture.md](architecture.md)|Require reliable parent snapshots and evaluation demand|

## W13

**Use a verified custom image and retained data** · V5 · Supply · 9–16 days

Depends on [W07](#w07), [W08](#w08). Keep image risk away from the control plane.

- Start with disposable builder and approved mirror.
- Paths `build/attest.go`, `storage/volumes.go`, `build/isolation_test.go`, `storage/isolation_test.go`, `control/migrations/007_volume.sql`
- Build signed OCI manifest, scan dependencies, add volume lease, attach one writer and export on detach.
- Run `go test ./build ./storage -run TestIsolation`
- Unsigned layer and second mount → refused before access.
- Capture denials, build spend, attach latency.
- Broken provenance → revert to signed platform seeds and unmount.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R052|Custom images, secure builds, provenance and volumes|deferred|[trust.md](trust.md)|Require disposable builder and signed lineage|

## W14

**Scale while reserving one host** · V6 · Infra · 12–21 days

Depends on [W07](#w07), [W08](#w08), [W16](#w16). Avoid buying capacity before measured demand.

- Start with measured capacity, three eligible cells and funding decision.
- Paths `fleet/cells.go`, `fleet/drain_test.go`
- Register profiles, fair queue, CAS leases, drain, test lost cell and restore sealed copies.
- Run `go test ./fleet -run TestDrain`
- One lost host during rolling update → no double placement or over-admission.
- Capture queue p95, spare capacity.
- No fence → quarantine and restrict to healthy single-cell cohort.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R053|Multi-host fairness, capacity reserves, warm slots and density|deferred|[architecture.md](architecture.md)|Require demand and failure headroom|
|R054|Draining, upgrades, fencing, degradation and recovery|deferred|[architecture.md](architecture.md)|Qualify failover before live fleet|

## W15

**Operate without a hosted dependency** · V7 · Enterprise · 18–32 days

Depends on [W08](#w08), [W09](#w09), [W13](#w13). Require a supportable disconnected recovery path.

- Start with rights cleared, customer key policy, disconnected lab.
- Paths `distribution/offline.go`, `distribution/offline_test.go`
- Add policy bundle, SSO role mapping and audit export, private routes, BYOC bootstrap, signed offline patch and restore drill.
- Run `go test ./distribution -run TestDisconnected`
- Expired signature, lost key and deleted record → fail closed, no resurrected data.
- Capture restore time, outbound count.
- Missing proof → withdraw bundle, preserve compatible backups.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R055|Self-hosted, BYOC, Private, enterprise SSO and offline updates|deferred|[trust.md](trust.md)|Require qualified operator and signed bundle|
|R056|DR, backup, export, audit, privacy, support and erasure|deferred|[trust.md](trust.md)|Rehearse disconnected restore with tombstones|

## W16

**Identify a price and segment worth testing** · V0 · Finance · 3–5 days

Depends on [W00](#w00). Test unit margins before promising discounts.

- Start with dated quotes and named workload.
- Paths `docs/vander/inputs.json`
- Reproduce model, reprice adverse mixes, separate observed tariff and hypotheses, issue signed stop or trial decision.
- Run `python -B docs/vander/model.py`
- Baseline example → 356000 µUSD. Negative contribution blocks sales, permits lab.
- Capture margin, cash, per success cost.
- Quote drift → withdraw claims, refresh before payment.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R057|Market claims and comparable pricing for seven platforms|recorded|[economics.md](economics.md)|Check primary links and distinguish capacity units|
|R058|CPU and RAM unit model, zero idle vs suspension and storage|recorded|[model.py](model.py)|Reproduce tariffs through exact unit tests|
|R059|Eight-hour example and historical competitor arithmetic|recorded|[results.md](results.md)|Compare all outputs with golden vector|
|R060|Hetzner rent, physical cores, SMT, 11/33/56 and 3.69 claims|recorded|[economics.md](economics.md)|Rebuild implied denominators and region constraints|
|R061|Mixes, duty, reserves, intermittent capacity, one and three hosts|recorded|[results.md](results.md)|Check stranded memory and failure scenarios|
|R062|Costs, cash, fees, fraud, support, contribution and stop loss|recorded|[inputs.json](inputs.json)|Check adverse and break-even cases|
|R063|Paid price, positive margins and cost per successful job|gate|[economics.md](economics.md)|Require measured retries and matched quotes|

## W17

**Qualify the first controlled pilot** · V8 · QA · 8–14 days

Depends on [W07](#w07), [W08](#w08), [W09](#w09). Prevent simulator results being sold as production evidence.

- Start with signed synthetic fixtures and independent reviewer.
- Paths `qualification/capture_test.go`, `qualification/hosted_restore_test.go`, `qualification/eligibility.json`, `qualification/run_capture.py`
- Bind deny baseline and preview, verify signed profile, collect VM and billing sidecars, drill hosted recovery with stale backup and revoked tenant per trust.md. The runner must pass TestHostedRestore and TestCapture and feed the same absolute external evidence file to bench.py per bench.md.
- Run `python -B qualification/run_capture.py`
- Unqualified Node or PTY → deny with zero spend. Foreign profile, nonce mismatch, resurrected tenant or late kill → HOLD.
- Capture latency, correctness, cap, incidents.
- Failed gate → revert to synthetic lab and reopen affected review.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R064|Runnable preflight and synthetic statistics feasibility|recorded|[bench.py](bench.py)|Reject missing access and failing distribution|
|R065|Warm, cold and resume timing, accounting, cap and isolation targets|gate|[bench.md](bench.md)|Require controlled VM records and independent sidecars|
|R066|Supply chain, patch response, incident readiness and residual risk|gate|[trust.md](trust.md)|Verify signed releases and recovery drills|

## W18

**Decide on paid and regional expansion** · V9 · Product · 10–20 days

Depends on [W10](#w10), [W14](#w14), [W17](#w17). Require a legal, economic and operational case for each market.

- Start with signed hosted recovery and common gates, new explicit authorization and pilot evidence. W15 only for private or offline offerings and mature R067 before launch.
- Paths `release/decision.md`, `release/region_test.go`
- Verify cohort economics and comparators, qualify each enabled V5–V7 path, obtain legal and operational sign-off, schedule reversible canary.
- Run `go test ./release -run TestRegion`
- Foreign support route or missing processor reconciliation → regional hold.
- Capture fraud, availability, contribution.
- Failed canary → revoke new access, restore prior region and refund.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R067|Commercial comparator, mature availability and measurement confidence|gate|[bench.md](bench.md)|Prove matched successes and three 30-day periods|
|R068|Saudi and Gulf providers, bilingual support and residency|deferred|[economics.md](economics.md)|Require provider evidence, transfer map and regional authorization|
|R069|GPU, new OS, additional regions and expanded console|deferred|[product.md](product.md)|Require qualified demand and staffing|
|R070|Controlled launch, public benchmark and outreach|gate|[README.md](README.md)|Fresh approval after commercial gates|

## W19

**Migrate only tested client operations** · V4 · DX · 4–8 days

Depends on [W09](#w09), [W01](#w01). Avoid implying behavioral equivalence from matching names.

- Start with approved SDK versions and wire recordings.
- Paths `clients/compat/matrix.json`, `clients/compat/golden_test.go`
- Map versions, reject unsupported actions, compare errors and cancellation in controlled mocks, publish limitations.
- Run `go test ./clients/compat -run TestGolden`
- Unsupported stop mapping and public preview → explicit unsupported response, no charge.
- Capture mapping coverage and rejects.
- Upstream drift → hide affected version until retested.

|ID|Requirement|Disposition|Evidence or design|Verification / gate|
|---|---|---|---|---|
|R071|Versioned migration adapters and limitations|deferred|[product.md](product.md)|Require client demand, pinned fixtures and negative parity tests|
