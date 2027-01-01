# Decision record and runtime contract

Status proposed for a disposable Linux lab. [Static evidence](rea.md) and [cost model](economics.md) constrain these choices. Targets below are policy choices until measured.

## ADR 1 · Choose one lifecycle owner

Ratings 1 poor to 5 strong. Weighted sum out of 5 uses state fidelity 25%, isolation potential 25%, delivery speed 20%, rights confidence 15%, operations 15%. These are engineering judgments. Review gates override any score.

|Design|State|Boundary|Speed|Rights|Ops|Score|Reason to reconsider|
|---|---:|---:|---:|---:|---:|---:|---|
|Nightona-led with Docker|1|2|4|2|3|2.30|Trusted internal containers only, or demonstrated VM runner with real memory restore and acceptable source obligations.|
|E2B Embed behind a thin policy API|5|4|4|3|2|3.80|Best lab parity. Custom artifacts, host privileges and auxiliary stores could disqualify.|
|Nightona API plus E2B runtime|4|4|2|2|1|2.85|Only if an existing client base pays for runner adapter parity and disabling the Nightona scheduler.|
|Stock Firecracker with minimal Go supervisor|3|4|1|5|4|3.30|Fallback. More guest tooling and snapshot work, simpler update ownership.|

With rights and ops at 30% each, state 15%, boundary 15%, speed 10%, stock scores 3.85 vs Embed 3.25. Evidence confidence high for calls and licenses at inspected paths, medium for integration, low for performance and staff estimates. If provenance, disabling public ingress/wake or independent watchdog placement cannot be proved by day 10, freeze Embed, move to stock with jailer, signed seed rootfs, vsock guest RPC, per-VM TAP and explicit snapshot manifests. Add 20–35 engineer-days, defer preview and pilot. No binary interchange. Do not build a VMM.

## ADR 2 · One database for Vander

```text
SDK / CLI -- TLS --> policy API --> PostgreSQL (identity, intent, holds, journal, outbox)
                         |                 ^ signed grant / fenced event
                  private adapter          |
                         |          independent host supervisor + local durable spool
                         v                 | cpu.stat, memory allocation, watchdog
                Embed API -> placement -> orchestrator -> Firecracker -> envd
                         |                      |                       |
              internal template store        netns -> deny gateway    guest
separate preview origin -> token gateway -> private proxy -> approved port only
```

One host, distinct Unix users and trust domains. A host compromise defeats local measurement. Keep all work synthetic until separation, independent reconciliation and blast-radius review. PostgreSQL supports row locks, serializable transactions, constraints, time-indexed ledgers, outbox and point-in-time restore. Separate Vander database and role from runtime migrations. No new queue, Kubernetes, cache, warehouse or billing vendor. Inherit only required Embed dependencies in its isolated cell (runtime state/cache in its PostgreSQL and Redis, ClickHouse/Vector for native logs where required, optional collector off). Confirm by removing optional services one at a time and replaying create/restore. Never remove a required dependency on speculation. Local encrypted NVMe for lab snapshots, off-host encrypted object storage and external control DB before durability promises.

Vander owns identity, budget, desired intent, external IDs, cell assignment and public grants. Embed alone chooses its node and owns internal state. A host-side admission shim at the launch boundary must validate the grant **before** each start, including builds, resume and proxy routes. If the pinned release cannot expose this hook use the fallback. Keep gateway and control traffic unreachable from guests. No direct SDK credentials for the engine. Disable automatic backend wakes, competing idle timers and untracked creation paths. Capacity checks fail closed.

### Storage contract

Proposed PostgreSQL tables. All resource keys UUID scoped to org, times timestamptz UTC, amounts nonnegative bigint micro-USD, counters bigint, multiplication numeric(38,0). Composite tenant FKs and row policies enforced even on workers. Unique keys below supplement primary IDs.

|Rows|Columns and invariants|
|---|---|
|org, member, key, project, agent, task|org plus subject, role, scopes, key digest, expiry, revoked_at, project/agent/task parent. Task server-issued, immutable ancestry.|
|sandbox, operation|id, task, backend_id, desired, actual, revision, epoch, cell, template_digest, expires_at. Unique (cell,backend_id). Operation unique (org,principal,action,idempotency_key), normalized request hash and terminal response.|
|host, lease, outbox|boot_id, cell, allowed_profile, free_cpu, free_mib, heartbeat, drain. Unique (sandbox,epoch), nonce, supervisor, deadline, grant_seq. Outbox unique (operation,step), attempts, available_at, confirmed_at.|
|budget, hold, hold_line|scope, period_start, ceiling, spent, held, currency, plan_version. Unique (scope_type,scope_id,period_kind,period_start). Hold unique (sandbox,epoch,grant_seq), max_u, expires, final_seq, status. Each hold_line maps one affected budget.|
|usage, entry, posting, invoice|Unique (hold,seq), cumulative_us, mib_us, stored_mib_us, boot, elapsed_us, evidence digest. Entry unique (hold,reason,external_ref), paired signed postings per currency sum to zero. Invoice snapshots period and entry IDs, unique invoice membership per debit.|
|snapshot, edge, deletion, audit|digest, owner, parent, profile, key_ref, size, expiry, committed, references, tombstone. Unique (parent,child). Actor, decision, revision, event time, redacted hash.|

### Lifecycle and failure semantics

```text
REQUESTED -> RESERVED -> STARTING -> READY <-> BUSY
                               READY -> QUIESCING -> PAUSED -> RESUMING -> READY
                     any live state -> STOPPING -> TERMINATED -> PURGED
       ambiguous result -> UNKNOWN -> reconciled prior state or STOPPING
```

Transitions use expected revision and desired state, one active mutator. TERMINATED is irreversible. A tombstone wins against stale ready events. Invalid transitions return 409. See [API](api.json).

1. Create verifies scoped key, template and prepaid capacity. Commit intent, hold and outbox together. The adapter claims a step via SKIP LOCKED. Place within the only cell. Supervisor persists highest epoch and grant sequence before launch, validates one boot ID and a single-use challenge. Readiness means guest health, initialized network policy, active meter and successful no-op. Failed starts are operator cost. On client timeout poll the same operation, never allocate another ID. After three attempts with 100/300/900 ms capped jitter and a 30 s deadline, mark UNKNOWN and find by external ID before any replay.
2. Command checks epoch, path root and remaining wall/byte quotas. envd emits stdout/stderr frames with stream sequence then exactly one exit, timeout or cancellation. Reconnect with cursor for 60 s, 1 MiB bounded buffer, explicit gap error. Stop child group on 30 s default, 300 s maximum, TERM then KILL after 2 s within grant. DELETE invalidates input immediately. Cancellation also uses an idempotent operation. No blind retry of side effects.
3. Preview exchanges a one-use 30 s audience/port/epoch nonce at a separate origin for a 5 min host-only secure cookie. Check project and epoch each request, strip platform headers, bounded WS, revoke on pause. No cached public switch or implicit wake. Unauthorized grants produce 404. User confirms explicit metered wake.
4. Idle means 120 s without input, meaningful output, foreground process, active transfer or valid keep-awake lease. No CPU-only heuristic. Renew a background lease for ≤5 min at a time within budget and absolute TTL. Warn for 30 s then recheck revision, process tree and input atomically. Freeze, drain, seal memory and disk, verify checksums and commit pointer, revoke network, kill VM and prove RAM release. Keep billing resident only until confirmed release or the disclosed stop boundary, whichever is earlier. A refused pause returns READY only with a valid grant, otherwise stop. No silent downgrade to disk-only.
5. Resume takes a new epoch, admission and hold. Require matching architecture, CPU feature mask, kernel, VMM, device layout, page size, template and snapshot format. Reissue identity, entropy, monotonic mapping and network before access, invalidate old secrets and TCP sessions. Incompatibility → 409 and explicit disk export or cold rebuild. One paid storage interval per retained byte, 24h default, 7d opt-in limit. Checkpoint a quiesced, secret-free seeded parent, record input and toolchain digests, reserve each child separately, use immutable encrypted base, fresh overlays and keys. Never fork live credentials. Cancel loses races to already committed builds, then enqueue deletion. Trace reachable children before transactional ref removal. Two-pass GC after 1h quarantine, pending erasure tracked until no references.
6. Two missed 2 s heartbeats fence admission. Supervisor limits grants independently of API connectivity. On boot load durable epoch, invalidate old leases, enumerate actual VMs, stop unknowns, reconcile outbox, holds, snapshots and tombstones every 5 s. Reject stale events, deduplicate by key. Expiry alone cannot establish death. Require positive kill receipt or host power fence before reassignment, otherwise quarantine. Reconcile orphan storage daily.
7. Running usage settles to prepaid postings. A confirmed stop seals a final sequence, releases unused holds, issues a receipt including prices, units, refunds and residual fractions. Daily compare supervisor spool, counters, hold lines, journal, invoice and processor settlement. Any mismatch freezes collection, yields a dispute record and compensating refund after verification. Append-only roles, no direct balance edits. Missing charge evidence favors customer.

## ADR 3 · Bound money before execution

One trial shape 2 vCPU/4096 MiB. Measure the dedicated host VM cgroup v2 cpu.stat usage_usec delta including VMM threads, excluding shared control and unrelated build work. Bill from READY to confirmed stop, counting idle-resident allocation. No customer charge during initial boot or failed wake. Paused and stored bytes use sealed allocated MiB × monotonic microseconds, terminated compute zero. No paid egress initially, enforce byte ceiling. [Unit model](model.py) floors aggregate debit to micro-USD, carries fractional remainder within the same budget period and drops sub-unit dust at close. Round holds upward. Avoid rounding each event to cents.

- In one transaction bind currency and tariff, lock unique request and all task, sandbox, agent, project, organization, day/month and prepaid wallet rows in canonical order. Create missing period rows with uniqueness before locking. Recheck ancestry, expiry and spent + held + proposed ≤ ceiling for **every** row. Prepaid balance = settled funding less debits plus credits, subtract outstanding holds once. Persist authorization and outbox or rollback all. Retry serialization failures up to three times under same key. No unsigned, future or repeated grants. Replays return status without extending deadlines.
- Enforce cpu.max 200000/100000, no burst and verify period behavior. A host issues a boot-scoped challenge at monotonic t0. Authorize at most until t0+5 s, stop independently by t0+6 s, discard stale responses, reserve for 6 s plus two CPU periods (12.4 CPU-s and 24 GiB-s = **140 µUSD** ceil). Clock drift or missed scheduling can violate physical bounds. Add measured margin before launch. Never bill excess. At t0+3 s request next nonoverlapping interval with its own hold, never extend the old one. Settle counters at handoff with no overlap and never reuse the stop allowance. If emergency stop fails isolate host, operator absorbs all unreserved usage.
- Clip grants before UTC rollover with drift allowance or reserve full maximum against both adjacent periods until attribution. Reject uncertain clocks. Separate stored-object hold for full promised TTL before seal, using maximum uncompressed size and MiB ceiling, settle actual bytes, release remainder, auto-expire on failed extension. If insufficient, alert and stop without snapshot per disclosed policy. Thresholds 50/80/95%, no paid action beyond headroom. Daily and monthly limit reductions below committed amount rejected until stop. No retroactive debt.
- Fsync cumulative samples at least each second to an isolated local WAL, sign with host identity, ack only after durable insert. Hold on gaps, reject conflicting duplicates and regressions. Close once with serialized budget locks, unique journal ref, actual ≤ reserved and all relevant ceilings. Refund through opposite postings referencing original, total refunds bounded by original, do not silently replenish period limits. On unavailable meter, full spool, missing samples or expired grant, deny start/renew and stop. After fencing, 24h unresolved → waive uncertain interval, release and ignore late bills. Provider covers all excesses, rounding loss and compromised evidence. Economic loss may exceed one interval under host compromise.
- [SQL fixture](race.sql) exercises shared locks, duplicates and clamping only. [Python checks](tests.py) add reordered cumulative samples, gaps and simulated fence. Neither verifies a real watchdog, clock drift bound, PostgreSQL failover or all production invariants.

## ADR 4 · Growing and changing the system

Equal weighted per-organization deficit round robin, cost per launch max(vCPU/2, MiB/4096), FIFO within project, 30 s queue TTL then 429. Start with two per org, reserve headroom per [model](inputs.json). One warm clean template slot, destroy after assignment. For V6 keep one independent Embed host per cell, control router selects compatible cell by free hard RAM then CPU then cached template, lease with revision CAS. No direct cross-cell VM reschedule, move only verified sealed copies. Reject when N+1 would fail. At sustained queue p95 >2 s or >70% safe capacity for four weeks consider an additional cell subject to economics. Drain by removing placement eligibility, stop renewals at declared maintenance cutoff, export compatible checkpoints or wait to TTL. Canary signed N+1 with old readers, compare five synthetic journeys, drain on mismatch. Keep previous image and manifest while snapshots need it. No forced unsafe resume.

## ADR 5 · Language experiments

Keep Go runtime and Go policy/SQL transactions to minimize language boundaries. React/TS console, native Python/TS clients. Rust is attractive for privileged supervision with ownership-safe parsing, but staffing, FFI and release matrix must beat small Go wrapper. No new kernel probes until counter accuracy fails. C or Rust eBPF would need verifier, privilege and kernel coverage. C/C++ requires named owner, fixed-size versioned ABI, fuzzing, ASan/UBSan/TSan, ≥90% branch coverage of boundary code and immediate signed rollback. Retain Nest/Go clients as reference behaviors only.

On identical pinned hosts replay 100k seeded lifecycle and usage records at concurrency 1/16/64 five times each against unchanged upstream, profile-optimized Go, process wrapper and isolated Rust candidate. Compare terminal states, bytes, ordering, p95 and p99, RSS, CPU/job, crash recovery and engineering weeks with the same fixtures. Cap tests and parity mandatory, schedule rewrite only for ≥25% improvement in measured bottleneck, ≤5% regression elsewhere and <6 month payback including maintenance. Revert via versioned adapter switch. No rewrite, benchmark win or container-based VM extrapolation claimed.
