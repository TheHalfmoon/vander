# Implementation coverage

Verified means the specified deliverable or feasibility check passed in its stated scope. W00 records include baseline planning evidence from PR 1. Partial includes design-only work and disconnected components. Blocked includes deferred paths. Row status never upgrades its parent order.

|Order|Decision|Evidence and outstanding gate|
|---|---|---|
|W00 Reproduce the planning baseline|PASS|[docs/vander/verify.py](../docs/vander/verify.py) · Clean baseline and negative fixtures|
|W01 Approve a source and brand inventory|HOLD|[supply/launch-review.md](../supply/launch-review.md) · Digest checks and prior REA only. Obtain rights and independently verify release chain|
|W02 Qualify a disposable host|HOLD|[runtime/host.py](../runtime/host.py) · KVM denied, delegated cgroup absent|
|W03 Give callers a scoped identity and recoverable create operation|HOLD|[control/test_service.py](../control/test_service.py) · Local scopes and atomic replay. Missing external identity and durable remote orchestration|
|W04 Boot an isolated computer and reconcile its death|HOLD|[runtime/adapter.py](../runtime/adapter.py) · Read-only adapter. No jailer or boot|
|W05 Authorize only affordable work|HOLD|[control/store.py](../control/store.py) · Synthetic journals. Require signed pricing, alerts, immutable DB roles and real settlement|
|W06 Enforce measured execution windows|HOLD|[runtime/meter.py](../runtime/meter.py) · Local timer and WAL. Missing independent stop and integration|
|W07 Save and resume a paid session|HOLD|[snapshots/README.md](../snapshots/README.md) · Synthetic checkpoints. No memory, storage billing or implicit wake|
|W08 Keep guest traffic and previews private|HOLD|[control/test_operator.py](../control/test_operator.py) · Local revocation, webhooks and drain. No guest policy, preview or secrets|
|W09 Complete one safe task from either client|HOLD|[clients/README.md](../clients/README.md) · Both SDKs and CLI. Missing PTY and live stream|
|W10 Test a controlled developer pilot|HOLD|[commercial/README.md](../commercial/README.md) · Offline consent and payment events. No provider, invitation or paid trial|
|W11 Hand off a browser or desktop session safely|HOLD|[interactive/README.md](../interactive/README.md) · Trusted browser fixture. Missing desktop transport and guest|
|W12 Fork a reproducible evaluation without sharing writes|HOLD|[snapshots/test_store.py](../snapshots/test_store.py) · Independent local COW. No distributed lineage or VM forks|
|W13 Use a verified custom image and retained data|HOLD|[builds/policy.py](../builds/policy.py) · Manifest and lease checks only. No build or persistent mount|
|W14 Scale while reserving one host|HOLD|[runtime/fleet.py](../runtime/fleet.py) · Local placement. No physical failover or signed host state|
|W15 Operate without a hosted dependency|HOLD|[distribution/README.md](../distribution/README.md) · Offline SQLite rehearsal. No enterprise identity, signed updates or hosted recovery|
|W16 Identify a price and segment worth testing|HOLD|[economics/README.md](../economics/README.md) · Model decision only. No observed paid demand or matched live job quotes|
|W17 Qualify the first controlled pilot|HOLD|[engineering/README.md](../engineering/README.md) · Local tests. No qualified VM population or production exercise|
|W18 Decide on paid and regional expansion|HOLD|[docs/vander/orders.md](../docs/vander/orders.md) · No regional approval, paid demand, launch or availability evidence|
|W19 Migrate only tested client operations|HOLD|[migration/README.md](../migration/README.md) · Four offline profiles. No upstream parity qualification|

|Requirement|Order|Status|Baseline check or remaining gate|
|---|---|---|---|
|R001 Public repository identity, baseline, branch, conventions and preservation|W00|Verified|Recheck remote against recorded main and inspect diff|
|R002 Scoped disk ownership, zero spend and no live deployment|W00|Verified|Validate execution boundary and run inventory|
|R003 Founder decision, English handoff and Arabic summary|W00|Verified|Locate decisions, risks and next action without chat|
|R004 Dependency graph, estimates, per-order inputs and acceptance|W00|Verified|Resolve all dependency and requirement links|
|R005 Schema, IDs, omissions, links, cost and dashboard validators|W00|Verified|Corrupt controlled copies and reject drift|
|R006 Standalone bilingual filters, evidence, risks, prices and next steps|W00|Verified|Regenerate offline and test language switch|
|R007 Clean checkout, bootstrap, offline route and first task|W00|Verified|Fresh reader runs W00|
|R008 Frozen independent reviews, conflicts, fixes and retests|W00|Verified|Bind decision to commit and identify post-review diff|
|R009 Trace counts and four readiness decisions|W00|Verified|Compare totals and hold evidence|
|R010 Checkpoint publication, PR, SHA, tree, manifest and verified cleanup|W00|Verified|Remote readback and inventory receipt before exact removal|
|R011 Nightona ancestry, maturity, version and commit differences|W01|Partial|Compare tag merge base and rename history|
|R012 Dashboard, CLI, API, auth, organization and preview path|W01|Partial|Follow mutation to guarded API and proxy tests|
|R013 Python, TypeScript, Java and Ruby user paths|W01|Partial|Resolve wrappers, generated clients and tests|
|R014 Runner, jobs, snapshots, hosted services, deployment and docs|W01|Partial|Verify refusal, compose images and upstream names|
|R015 E2B license, Embed topology and Linux prerequisites|W01|Partial|Resolve runtime and nested licenses and deployment limits|
|R016 E2B SDKs, API, scheduler and placement|W01|Partial|Trace duplicate create through gRPC admission|
|R017 Orchestrator, Firecracker, envd, network and cgroups|W01|Partial|Inspect launch, control boundary and guest start|
|R018 Templates, storage, pause, resume, checkpoint and multi-host limits|W01|Partial|Check refusal tests, storage modes and pinned gaps|
|R019 Compare Firecracker, Kata, gVisor and Cloud Hypervisor|W01|Partial|Verify canonical paths and VMM trade-offs|
|R020 Evaluate containerd, BuildKit and Cilium|W01|Partial|Inspect OCI and policy boundaries|
|R021 Evaluate OpenMeter, Lago, Playwright and noVNC|W01|Partial|Verify event, billing, browser and viewer boundaries|
|R022 Optional integrations, identity ambiguity and independent alternatives|W01|Verified|Ensure no critical dependency or private identifier in public materials|
|R023 Exact component SBOM, rights by use, grants, marks, notices and source offers|W01|Partial|Approve artifact digests and per-file rights before import|
|R024 Package, domain, secret, telemetry and migration map|W01|Partial|Canary version pair, no upstream leakage|
|R025 KVM access, SKU, acceptable use and host selection|W02|Blocked|Require unprivileged API 12 plus eligibility record|
|R026 Weighted choices, reversals and language parity protocol|W03|Partial|Recompute scores and require comparable measurements|
|R027 PostgreSQL, service roles, state machine, failure boundaries and outbox|W03|Partial|Crash during operation and replay|
|R028 Versioned API, error codes, retries, timeouts and cancellation|W03|Partial|Validate operation and error examples|
|R029 Cloud key scope, role model, project and task ownership|W03|Partial|Reject cross-project resource access|
|R030 Single-host placement, epochs, readiness and reconciliation|W04|Partial|Fence old boot and observe no duplicate start|
|R031 Rewrites including Rust, C, C++ and eBPF|W04|Blocked|Only after parity, bottleneck and payback tests|
|R032 Task, sandbox, agent, project, organization, periods, prepaid and alerts|W05|Partial|Atomic cap at every ancestor under contention|
|R033 Immutable journal, refunds, settlement, precision and invoice|W05|Partial|Reconcile original, correction and held balances|
|R034 Concurrent reservations and duplicate debit feasibility|W05|Verified|Replay 64 requests against disposable PostgreSQL|
|R035 Synthetic overrun, missing event, clock regression, crash and retries|W06|Verified|Run offline tests and inspect waiver|
|R036 Trusted CPU, RAM, stored bytes, durable events, watchdog and bounded exposure|W06|Partial|Measure with independent clock and kill proof|
|R037 Smart Sleep, background leases, grace, memory and wake|W07|Partial|Freeze a protected task and validate saved nonce|
|R038 Storage fees, retention, snapshot compatibility and disposal|W07|Partial|Check TTL charge and incompatible manifests|
|R039 Host hardening, least privilege, rate limits and tenant isolation|W08|Partial|Independent canary and identity checks|
|R040 Controlled internet, deny rules, metadata and private networks|W08|Blocked|Mock policy service and verify deny cases|
|R041 Authenticated preview, secrets, environment and redaction|W08|Blocked|Revoke while connected, check captured canaries|
|R042 Mining, spam, abuse, reputation, fraud, appeals and emergency shutdown|W08|Partial|Run incident and suspension tabletop|
|R043 Personas, coding, app building, data, evaluation and RL segments|W09|Partial|Tie success measures to proposed jobs|
|R044 Five-line quickstart, matching Python and TypeScript fixture and cleanup|W09|Verified|Run both success and injected failure|
|R045 CLI, file, PTY, process, stream, exit, SDK and quota behavior|W09|Partial|Check terminal and cursor failure parity|
|R046 Python and Node templates, allowed packages, console, logs and MCP tools|W09|Partial|Inspect signed package and scoped tool calls|
|R047 30/60/90 sequencing, staffing, contingency and pilot exclusions|W10|Partial|Check dependencies before inviting five developers|
|R048 Card-verified trials, consent, prepayment and fair suspension|W10|Partial|No payment before approval and processor tests|
|R049 Chromium, Playwright, screenshots, sessions, streaming and recording|W11|Partial|Start after browser demand and privacy approval|
|R050 Linux desktop, remote viewing, consent, takeover and audit|W11|Partial|Require dedicated session and revocation tests|
|R051 Fork, copy-on-write, reproducible seeds, parallel trials and GC|W12|Partial|Require reliable parent snapshots and evaluation demand|
|R052 Custom images, secure builds, provenance and volumes|W13|Partial|Require disposable builder and signed lineage|
|R053 Multi-host fairness, capacity reserves, warm slots and density|W14|Partial|Require demand and failure headroom|
|R054 Draining, upgrades, fencing, degradation and recovery|W14|Partial|Qualify failover before live fleet|
|R055 Self-hosted, BYOC, Private, enterprise SSO and offline updates|W15|Partial|Require qualified operator and signed bundle|
|R056 DR, backup, export, audit, privacy, support and erasure|W15|Partial|Rehearse disconnected restore with tombstones|
|R057 Market claims and comparable pricing for seven platforms|W16|Partial|Check primary links and distinguish capacity units|
|R058 CPU and RAM unit model, zero idle vs suspension and storage|W16|Verified|Reproduce tariffs through exact unit tests|
|R059 Eight-hour example and historical competitor arithmetic|W16|Verified|Compare all outputs with golden vector|
|R060 Hetzner rent, physical cores, SMT, 11/33/56 and 3.69 claims|W16|Verified|Rebuild implied denominators and region constraints|
|R061 Mixes, duty, reserves, intermittent capacity, one and three hosts|W16|Verified|Check stranded memory and failure scenarios|
|R062 Costs, cash, fees, fraud, support, contribution and stop loss|W16|Verified|Check adverse and break-even cases|
|R063 Paid price, positive margins and cost per successful job|W16|Blocked|Require measured retries and matched quotes|
|R064 Runnable preflight and synthetic statistics feasibility|W17|Verified|Reject missing access and failing distribution|
|R065 Warm, cold and resume timing, accounting, cap and isolation targets|W17|Blocked|Require controlled VM records and independent sidecars|
|R066 Supply chain, patch response, incident readiness and residual risk|W17|Partial|Verify signed releases and recovery drills|
|R067 Commercial comparator, mature availability and measurement confidence|W18|Blocked|Prove matched successes and three 30-day periods|
|R068 Saudi and Gulf providers, bilingual support and residency|W18|Blocked|Require provider evidence, transfer map and regional authorization|
|R069 GPU, new OS, additional regions and expanded console|W18|Blocked|Require qualified demand and staffing|
|R070 Controlled launch, public benchmark and outreach|W18|Blocked|Fresh approval after commercial gates|
|R071 Versioned migration adapters and limitations|W19|Partial|Require client demand, pinned fixtures and negative parity tests|
