# R042 · Local abuse response

Use the trusted process that owns a running `control.microvm.MicroVM` and its private SQLite cell. The operator supplies the existing cell owner credential. Task keys cannot perform case actions. The workflow covers the ordinary Firecracker development profile only. It has no public incident endpoint, distributed authority, automatic fraud detection, separate reviewer identities or external appeal desk. Use synthetic reports without sending traffic or storing customer content.

## Operator procedure

1. Validate the report against the local task and organization catalog. Classify it as `mining`, `spam`, `reputation`, `fraud` or `emergency`. Use `task` for one task and `org` for the entire organization. Record the case ID with the operator handling the review. Each report creates a distinct case. A report alone leaves admission open.
2. Suspend the case. Check the captured sessions. The same transaction denies task requests, including reads, replay and requests with replacement credentials. Organization suspension covers tasks added later. The worker checks the incident before its next action. A previously claimed action may finish while the stop is pending.
3. Keep the normal sweeper running. Retry confirmation after `STOP_PENDING`. Escalate any persistent pending state, receipt failure, missing cleanup or accounting mismatch to the host operator. Preserve the private database and fence directory. Never force a release or reinstate solely because a timer expired.
4. Inspect the confirmation and audit history. Keep confirmed cases blocked while reviewing evidence. If suspension was mistaken, reinstate the specific case. Other active cases still apply. A valid task credential can create a fresh sandbox with a new request key. The old guest, deleted files and revoked credentials stay unavailable. Settled usage remains on the shadow ledger.

```python
from control import incidents

case = incidents.report(vm, owner_token, "task", "demo-task", "spam")
incidents.suspend(vm, owner_token, case)
record = incidents.inspect(vm, owner_token, case)
# Once the owning worker has stopped the sessions
incidents.confirm(vm, owner_token, case)
confirmed = incidents.inspect(vm, owner_token, case)
# Only after upholding a mistaken-suspension appeal
incidents.reinstate(vm, owner_token, case)
```

Transitions append an owner event and an outbox record in the same transaction. Repeated suspension or confirmation within the active state and repeated reinstatement do not duplicate transitions. Inspect returns case metadata, session proofs, gross units and ordered events. The local owner is a shared authority. Audit history identifies that role only.

## Evidence and failure handling

For a bound session, confirmation rechecks the recorded epoch, boot and scope against the separate guardian's authenticated receipt and the kernel cgroup check. The guardian runs on the same host and relies on the trusted host and shared secret. An unbound launch requires no samples or claimed job lease and the controller's explicit waiver. The workflow distinguishes this from a guardian proof.

The worker owns reclamation and settlement. A missing fence during stop leaves the box quarantined and the reservation held. Once the proof is valid, recovery can waive interrupted work. A receipt damaged after settlement blocks confirmation without reversing the previous settlement. Each target must have no active job, checkpoint, sleeper, sandbox file or remaining hold. Confirmation compares the terminal sample with the shadow journal and checks both reservation movements and the box budget. The fault test also checks task, organization and wallet totals. Historical operation records follow ordinary retention.

## Verification

Run as an ordinary Linux user with delegated scopes, KVM and the prepared private asset directory.

```sh
VANDER_CELL_ASSETS=../dev-assets python3 -B -m unittest -v control.test_incidents
```

All three tests passed on Ubuntu WSL with KVM enabled. They exercised a live stop, missing guardian verification and restart recovery, a damaged receipt, inconsistent budget state, unauthorized actions, blocked replay and key replacement, overlapping cases, dynamic organization membership, and successful fresh launch after appeal. Without provisioned assets the two live tests skip.

Review remediation compares every shared and per-box held and spent total against all committed movements in the same development transaction. The full scan is suitable for this small private ledger only. Wallet, organization and task residuals now block confirmation. All 14 stream, gateway and incident tests passed after correction in 30.641 seconds. Independent review predates the correction.
