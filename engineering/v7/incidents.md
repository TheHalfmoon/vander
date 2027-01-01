# R042 Â· Local abuse response

Use the trusted process that owns a running `control.microvm.MicroVM` and its private SQLite cell. The operator supplies the existing cell owner credential. Task keys cannot perform case actions. The workflow covers the ordinary Firecracker development profile only. It has no public incident endpoint, distributed authority, automatic fraud detection or external appeal desk. Use synthetic reports without sending traffic or storing customer content.

At startup the trusted host administrator pins an independently provisioned raw 32-byte Ed25519 public key once per VM controller. Verify its SHA-256 fingerprint with the designated reviewer. Keep the private key on the reviewer's side. Never let the owner credential select or replace the pin through a case action. Without setup, suspensions and confirmations still work and appeals stay disabled. Anyone controlling the host process or database remains trusted.

## Operator procedure

1. Validate the report against the local task and organization catalog. Classify it as `mining`, `spam`, `reputation`, `fraud` or `emergency`. Use `task` for one task and `org` for the entire organization. Record the case ID with the operator handling the review. Each report creates a distinct case. A report alone leaves admission open.
2. Suspend the case. Check the captured sessions. The same transaction denies task requests, including reads, replay and requests with replacement credentials. Organization suspension covers tasks added later. The worker checks the incident before its next action. A previously claimed action may finish while the stop is pending.
3. Keep the normal sweeper running. Retry confirmation after `STOP_PENDING`. Escalate any persistent pending state, receipt failure, missing cleanup or accounting mismatch to the host operator. Preserve the private database and fence directory. Never force a release or reinstate solely because a timer expired.
4. Inspect the confirmation and audit history. Keep confirmed cases blocked while reviewing evidence. If suspension was mistaken, reinstate the specific case. Other active cases still apply. A valid task credential can create a fresh sandbox with a new request key. The old guest, deleted files and revoked credentials stay unavailable. Settled usage remains on the shadow ledger.

```python
from control import incidents

# Trusted host setup before accepting case actions
incidents.configure_reviewer(vm, reviewer_public_bytes)

case = incidents.report(vm, owner_token, "task", "demo-task", "spam")
incidents.suspend(vm, owner_token, case)
record = incidents.inspect(vm, owner_token, case)
# Once the owning worker has stopped the sessions
incidents.confirm(vm, owner_token, case)
confirmed = incidents.inspect(vm, owner_token, case)
request = incidents.appeal_request(vm, owner_token, case)
# The reviewer checks the exact request and signs it separately if approved.
incidents.reinstate(vm, owner_token, case, reviewer_signature)
```

The reviewer checks the confirmed record, evidence, case ID, scope, reason, reviewer fingerprint and action `vander.incident.reinstate.v1` before signing the exact JSON bytes returned by `appeal_request`. Return the raw 64-byte signature to the operator. A pending request is valid for five minutes on the trusted controller clock. Each request replaces any pending challenge for the same case. A restart requires a new pin setup and request. Leave the case blocked if the reviewer declines.

Successful reinstatement records the signed decision in `incident_appeals`, a reviewer approval event identified by key fingerprint, and the shared owner's transition with both outbox records in one transaction. Inspect returns case metadata, session proofs, gross units and ordered events. Repeated suspension and confirmation do not duplicate transitions. Reusing a completed approval fails with `INCIDENT_STATE`.

## Evidence and failure handling

For a bound session, confirmation rechecks the recorded epoch, boot and scope against the separate guardian's authenticated receipt and the kernel cgroup check. The guardian runs on the same host and relies on the trusted host and shared secret. An unbound launch requires no samples or claimed job lease and the controller's explicit waiver. The workflow distinguishes this from a guardian proof.

The worker owns reclamation and settlement. A missing fence during stop leaves the box quarantined and the reservation held. Once the proof is valid, recovery can waive interrupted work. A receipt damaged after settlement blocks confirmation without reversing the previous settlement. Each target must have no active job, checkpoint, sleeper, sandbox file or remaining hold. Confirmation compares the terminal sample with the shadow journal and checks both reservation movements and the box budget. The fault test also checks task, organization and wallet totals. Historical operation records follow ordinary retention.

## Verification

Confirmation and reinstatement each reconcile shared and per-box held and spent totals in one SQLite writer transaction. The development limit is 8,192 movements and 8,192 budgets per cell. Each size check reads at most 8,193 rows. If either table exceeds its cap, `RECONCILIATION_LIMIT` keeps the case blocked. Escalate to the host operator and preserve the ledger. Never truncate history to clear the limit. These caps bound shared reconciliation only. Session verification and writer contention still depend on workload.

Run as an ordinary Linux user with delegated scopes, KVM and the prepared private asset directory.

```sh
VANDER_CELL_ASSETS=../dev-assets python3 -B -m unittest -v control.test_incidents
```

Five incident tests passed on Ubuntu WSL with KVM enabled. They cover aggregate drift at the ledger limit, oversized tables, unauthorized and stale approvals, simultaneous redemption, overlapping cases, restart invalidation, live stop, receipt damage, quarantine recovery and a fresh launch after appeal. Without provisioned assets the two live tests skip. The sleeper restart test runs separately in `control.test_sleep`. The durable subclass remains outside the ordinary incident profile.

## Follow-up

The [independent recheck](appeal-panel.md) at 58ba5e11d1f9b7d6b32bc5f73aeb68896df93144 covers pinned separate reviewer keys, one-use case and instance binding, 300 second freshness and fail-closed ledger limits. Nine checks passed. R042 remains partial. Replace the refusal above 8192 rows with independently verifiable incremental totals and test durable sleepers and operational escalation. The guardian-present pre-appeal backup now also has a regression test.
