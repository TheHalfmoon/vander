# R048 / W10 Â· Offline payment sandbox

Run from the repository root with a fresh disposable database per test. The new order schema binds each authorization to an acceptance event. Discard earlier synthetic fixtures before running this revision.

```sh
python -B -m unittest -v commercial.test_adapter commercial.test_webhook commercial.test_handoff
```

## Local scope

The [test provider](../../commercial/test_webhook.py) signs synthetic USD notifications in memory and calls [TestWebhook.receive](../../commercial/webhook.py) with exact bytes. The receiver enforces a five-minute window, one test account per ledger, test-mode flags, synthetic IDs and a trusted local order. It commits the notification digest, object and [wallet](../../commercial/adapter.py) receipt together. Event ID reuse with different bytes fails. New event IDs for the same object and phase return the original receipt when intent and cents agree.

1. Post `consent-v1` and `verify` for the project. Bind an intent using `authorize(intent, project, cents)`. Only `payment_intent.succeeded` for the exact amount can settle it. Use only signed notifications for financial operations in this exercise. Direct wallet fixtures have no processor counterpart.
2. Post `terms-v2` to advance that project's required version. Both this change and `withdraw` cancel holds and entitlements and invalidate verification and outstanding orders. Obtain a fresh acceptance for the current version, verification and a new intent ID. A retry of the old acceptance returns its historical receipt. Read `sim.history(project)` for the ordered project decisions, requests, timestamps, versions, acceptance IDs and wallet snapshots. Local callers and database integrity are trusted. Each synthetic project represents one consenting principal.
3. Deliver `refund.created` or `refund.updated` with succeeded status. For a dispute, deliver `charge.dispute.created` with status `needs_response` then `charge.dispute.closed` with `won` or `lost`. The dispute object carries a `dp_test_*` ID, payment intent, amount in cents, currency and test flag. A pending case freezes its project and releases any hold. Unrelated projects continue. Refunds, losses and unresolved disputes together cannot exceed that intent's settlement. Resolve ordering errors and retry rejected deliveries.
4. Confirmed refunds release holds, record the full refund and freeze any uncovered balance. Local voluntary refunds still require available funds and no hold. Winning releases only that case. Losing removes available paid credit and cancels the entitlement. A shortfall keeps the project suspended for manual review. The simulator never collects a debt. Local appeals cannot remove a provider freeze.
5. Call `endpoint.reconcile("pi_test_A", {"re_test_part": 50})` against a trusted synthetic statement. Check `matched` for exact refund IDs and cents, then inspect pending cases, losses and net cents. The audit links committed delivery IDs and SHA-256 digests to wallet events. It excludes rejected webhook requests. For a 200-cent settlement followed by a 50-cent refund and a lost 150-cent case, net is zero even across concurrent redeliveries. A substituted refund ID fails matching.

## Hosted qualification remains open

No account, network, real customer records or financial transactions were used. This offline Stripe-style profile uses restricted identifiers and a single signature. A hosted test requires an approved provider test account, separate test signing material, a transport adapter for actual test IDs and payloads, and comparison against independent provider statements. Verify delayed settlement, retries, refunds, dispute outcomes and consent identity there before seeking pilot approval. No live payment or pilot authorization follows from this rehearsal.
