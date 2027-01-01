# R032 independent readiness review

I reviewed the pending SQLite grant changes over f99353c and engineering/v7/grants.md. Two timing cases need resolution before local acceptance. R032 remains partial for continuous billing, funded prepaid balances and Go/PostgreSQL parity.

- Major. In control/grants.py write, the old deadline is checked at request admission. After reserve, _open checks only the new deadline. I advanced the injected clock inside reserve from second 29 to second 31. The renewal still succeeded, moving a grant expiring at second 30 to second 59. Recheck the prior deadline after replacement and roll back a stale attempt.
- Major. In control/jobs.py execute and control/grants.py renew, a worker can cross the lease and old grant boundaries during settlement. I claimed at second 24 with a job deadline of 29 and a grant deadline of 30. My test runner returned at second 28. Advancing two seconds immediately after settle let the worker complete at second 30 with 3 spent and a fresh grant until second 58. Revalidate the worker lease and prior grant at the end of settlement. Verify rollback and quarantine on lease loss. These reproductions use an injected clock and describe time advancing inside a serialized transaction.

WSL Linux UID 1000 passed all 8 control.test_grants tests, including actual pwd execution, and 23 control.test_service, control.test_operator and control.test_wire.Wire regressions. Scoped git diff --check passed. I also tested the following cases independently.

- Sixteen concurrent creates alternating sandbox ceilings of 200 and 240 against a shared 250 cap produced one success, fifteen budget failures and one hold of 140 across all eight budgets.
- Sixteen concurrent identical renewals shared one operation and one revision change. Retrying the same key after expiry returned the stored acknowledgement with zero holds and no active grant.
- A simulated late return after expiry in the Linux development profile entered quarantine, left 140 held and spent zero. An unconfirmed stop retains funds.
- Audit publication uses the same SQLite transaction as the grant. The signed receiver test redelivered an identical event on rejection. Delivery receipts only update the delivery records. Execution consults local grant and credential state, so delayed notifications cannot authorize jobs.

No PostgreSQL, KVM, payment processor or multi-host checks were performed.

## Follow-up at bc7dc96d26c064ba56788f07830623db652123cc

**Accepted for the dedicated local SQLite profile. Both major findings are resolved.** The committed paths matched my retest and git diff --check passed. All 33 tests passed in WSL as UID 1000 across control.test_grants, control.test_service, control.test_operator and control.test_wire.Wire. The updated suite includes ten grant cases.

I independently reran both original injected-clock cases. Renewal crossing second 30 now fails with WINDOW and leaves the original revision, hold and single grant event intact. Linux development settlement crossing second 30 rolls back the worker sample, debit, replacement grant and outbox changes. The original 140 remains held in quarantine with zero spent. I repeated that check at second 29 when only the shorter worker lease had elapsed and observed the same result. The new checks bound authorization at the last application clock sample before commit. SQLite commit duration and independent timekeeping remain outside the guarantee. The broader R032 status remains partial.
