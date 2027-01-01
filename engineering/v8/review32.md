# R032 independent implementation readiness review

Reviewed engineering/v8/pg-grants.md at 50f8a03f64b0c562726b79dab8923ee3e7718c79. The isolated WSL PostgreSQL 18 archive run passed all 14 control.test_pg_grants cases with no skips. Disposition is blocked for the documented settlement invariant. Keep R032 partial.

## Blocker R032-01 | Lines 23-25 | Settlement and recovery

A separate PG18 run funded 140 units, executed real pwd and injected one exception in service.renew immediately after settle. The transaction rolled back, the job became failed with WORKER_FAILURE and the box kept revision 1, a 140-unit hold and zero journal debits. A second command was accepted and claimed. This permits repeated work against one reservation. The 422 savepoint handles insufficient funds only. The generic failure path in control/jobs.py discards the settlement and clears the active job.

Fence completed work with unresolved accounting. Retain the hold, persist metering evidence keyed by operation and lease, and reconcile exactly once before allowing another claim or releasing the reservation. A witness confirming process death alone cannot resolve a missing debit. Retest injected failure before commit, lost commit acknowledgement, worker restart and duplicate recovery through a peer. Require no second claim before resolution, one sample, one journal debit, matching balances and one settlement event.

## Major R032-02 | Lines 11, 23-25 and 34 | Period evidence

The mixed-ceiling test checks both period holds before revocation but checks only the task afterward. The PG suite does not exercise UTC rollover during grant loss. A stranded daily or monthly hold could pass. Add post-revocation assertions on both period balances and a UTC month-boundary case with an unresolved launch. Verify the old hold stays isolated until recovery, the expired lease cannot launch or settle again, and both old periods reconcile once. Keep the release claim qualified pending these checks.

## Integration owner retest

R032-01 corrected for a successfully captured measurement. The controller persists operation, lease, period and final counters with SETTLEMENT_PENDING before posting. Recovery uses the task lock, rejects a second launch and atomically inserts the sample, journal debit, budget movements and audit. A repeated posting after commit is a no-op. Measurement failure on a launched job retains the hold. Never clear an unconfirmed measurement merely on a timer. A crash before the first durable measurement still requires an independent execution record.

R032-02 corrected. Tests now assert the daily and monthly balances after revocation and inject a January to February UTC transition after completion. Two sweeps and a repeated claim left one debit, zero old holds and no unintended new period. All 16 PG18 tests passed. Keep C while cross-profile execution and external supervision remain incomplete.

Panels 8 and 9 found two major gaps. A bad first debit blocked later postings and expiry processing. An old pilot without the completion table could admit work. See [fault evidence, schema checks and 21 retests](grant-retest.md) for corrections to control/pg_grants.py and migration 005. Reconciliation of older pilots is separate.

R032-03 at e0d9155. An independent reviewer revoked a credential after real pwd but before recording, causing a missing journal debit. The stopping-state fix retains completed work without granting fresh authority. Both real pwd and a controlled nonzero sample now cover this transition.

R032-04 at 29edf91. Major. The principal interrupted an actual PG18 worker after pwd returned successfully and before measurement commit. Expiry sweeps maintained the 140-unit hold, but control/recovery.py accepted a valid synthetic empty-scope signature and released it for zero. The negative assertion failed on the original code. Recovery.accept now refuses zero-cost witness resolution for a service with durable measurement recording. [The boundary tests](test_meter_loss.py) require MEASUREMENT_REQUIRED, continued quarantine and the full wallet hold. Missing counters cannot be reconstructed from process death. Independent measurement recovery is still required.
