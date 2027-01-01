# Independent functional acceptance, panels 05 through 10

Reviewed 7bff042fadac9bf341ab1d21c012a46701378787. I verified HEAD and a clean tracked diff. This is one independent source and test review across six topics under section 17. No external endorsement, independent security assessment or production approval.

## Reproduction

Windows, Python with bytecode writes disabled. The following synthetic and local fixture runs completed here. I cleared VANDER_RECOVERY_PG and VANDER_RECOVERY_LINUX in the second interpreter. I launched no guests or PostgreSQL clusters.

- python -B -m unittest control.test_intervals edge.test_policy runtime.test_coordinator — 30 passed.
- python -B -m unittest control.test_recovery commercial.test_reconcile control.test_grants — 18 passed, two Linux cases skipped.

Earlier Linux and PG evidence cited below comes from repository test code and recorded results. It is historical evidence. These 48 passes do not independently establish host behavior at this SHA.

## 05 Runtime and virtualization

**Major · R030 · B for local engineering, hold production.** In control/microvm.py, fenced requires scope disappearance or emptiness and guardian.verify. recover quarantines a missing proof after binding. control/test_microvm.py Crash and engineering/v7/runtime.md document controller death and a damaged receipt retaining 600 units before a verified waiver. The local operator still controls both evidence and settlement. Separate the witness authority on an authorized host. Repeat controller and guardian loss plus stale proof replay and require one launch, no unverified release and one terminal accounting result.

## 06 Security and isolation

**Blocker for untrusted tenants · R039 · C.** runtime/jailer.py prepare returns HOLD. Its probe checks ChangeFileOwner refusal. runtime/jailer_test.py and engineering/v7/isolation-review.md demonstrate refusal and fixture readbacks. Successful isolated startup and simultaneous kernel enforcement remain unproven. Keep untrusted workloads disabled. Integrate an authorized guardian and delegated device controls, then verify effective per-thread principals, CPU, RAM, PID and I/O controls on two concurrent tenants and require clean teardown before reuse.

**Major · R042 · C.** control/incidents.py confirm now invokes _balances across all movements and budgets. This addresses the earlier box-only observation in engineering/v7/edge-review.md. The full scan runs inside the confirmation transaction and reinstate uses the same owner authority. This limits throughput and independent appeal review. Bound reconciliation work while preserving a consistent ledger snapshot and separate appeal authority. Repeat aggregate drift, concurrent case, appeal and durable sleeper tests under load.

## 07 Financial correctness and metering

**Major · R032 and R036 · C.** control/grants.py RenewableService explicitly excludes PostgreSQL. commercial/reconcile.py interval_events checks lease issuance and samples for linux-dev, uses peak KiB times wall time and emits stored=0. The passing interval and grant fixtures cover replay, deadlines, races and interrupted writes. They cannot establish continuous guest resource costs or funded multi-controller grants. Implement transactional PG renewal, independent continuous memory and retained byte-time records, external checkpointing and recoverable settlement across stores. Retest racing grants, lost replies, day rollover, checkpoint rollback and interruption between durable measurement and settlement. Compare each resource to an independent reference.

**Major for commercial use · R033 · B for offline scope.** commercial/reconcile.py and commercial/test_reconcile.py cover signed offline inputs, late delivery, changed records, conflicts and corrections. No independent processor custody is established by those fixtures. Keep charges disabled. Qualify a separate authorized sandbox feed and replay missing, duplicate, delayed and refunded records across a price change. Require one matching settlement and credit.

## 08 PostgreSQL and distributed recovery

**Major for distributed operation · R027 · B for scoped engineering.** control/migrations/003_dispatch.sql take checks project membership, generation, credential, hold and deadline under locks. control/dispatch.py commits the claim before taking the payload. engineering/v7/pg.py and engineering/v7/pg-review.md record foreign claim rejection, generation rotation, four claimants, controller loss and a pinned reader rollback. SQLite recovery tests passed locally. A same-host witness failure can leave funds quarantined indefinitely. Preserve this fail-closed behavior, qualify an independent witness and recovery operator, and replay the PG18 crash and reversal drills with lost proof, stale settlement and duplicate delivery on the qualified deployment.

## 09 Smart Sleep and Fork

**Major · R037 and R038 · C.** control/sleep.py _restore sets consuming before boot and removes the key after READY commits. control/vault.py keeps local deletion records. control/test_sleep.py and engineering/v7/sleep-review.md cover injected write refusal, competing wakes, exact restart billing and controller-only rollback. A post-wake stop failed intermittently. Restoring the vault itself lies outside this evidence. Require independently retained revocations and capture failure timing across each wake phase. Kill the controller during boot and disposal in a disposable authorized cell, restore stale copies and verify one authorized result, exact meter deltas and no resurrection of deleted state.

**Major · R051 · C.** control/microvm.py write permits a second sibling only on the ordinary profile with a parked parent and capacity. Journey.test_siblings and test_restore_loss in control/test_microvm.py exercise independent results and a lost acknowledgement after active PIDs return. engineering/v7/fanout.md records successful replacement and zero final holds. An interruption during restore itself, secure disposal and intermittent stop timing remain distinct gaps. Instrument restore and cleanup, repeat interruption before acknowledgement at multiple points and require intact siblings, independent balances and verified reclamation.

## 10 Networking and preview services

**Major · R040 and R041 · C.** edge/netns.py and edge/test_netns.py exercise a fixed peer and controlled mirror. edge/stream.py _output requires a succeeded job and _prove uses a local helper. Policy unit tests passed. These checks support synthetic namespace policy and retrieval of recorded output. They cannot establish live guest egress controls or in-guest ephemeral delivery. Keep deployment networking disabled. Bind policy and delivery to the real guest lifecycle and retest concurrent controlled DNS and package traffic, rollback, expiry, cancellation, disconnect and revocation during live output. Require no further release after revocation and audit authorization separately from transport completion.

## Decision

Retain the limited B and partial C classifications above. Hold untrusted, networked and paid deployment. No new reproducible local regression surfaced in these tests. The outstanding qualification and implementation gaps prevent full acceptance.
