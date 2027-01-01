# R048 · Stripe Connect test statements

**C. Keep financial activation on HOLD.** The [transport](../../commercial/stripe_sandbox.py)
supports a single connected test account with a restricted test key. All provider
requests are GETs to api.stripe.com over HTTPS with normal certificate and hostname
verification. The adapter does not follow redirects. Only fixed resource paths and
validated identifiers can reach the connection. The importer issues no charges,
refunds, subscription changes or other provider writes.

## Reproduce

    python -B -m unittest commercial.test_adapter commercial.test_handoff commercial.test_reconcile commercial.test_webhook commercial.test_stripe_sandbox

All 25 cases passed on Windows. The six new [tests](../../commercial/test_stripe_sandbox.py)
replace the TLS connection constructor with a loopback HTTP connection. They
exercise actual GET requests, header validation, JSON responses, delayed and
duplicate notifications, restart, dispute loss, local subscription cancellation,
consent withdrawal, live-mode rejection, conflicting amounts, incomplete lists,
HTTP 302 refusal, a recovered 503 and exhausted 429 retries. They use generated
test material. They establish neither a TLS handshake nor an externally verified
Stripe contract. No payment account or external API was used.

## Trusted operator procedure

1. Use a fresh, private Simulator .sim database per test account. Reopen the
   same database after an interruption. Provision StripeSandbox with the simulator,
   connected account ID, endpoint signing secret as bytes, a restricted test key
   limited to the three statement reads and optional subscription read and the explicit keyword sandbox=True.
   Keep all credentials out of logs, command lines, source files and receipts.
2. Follow the [consent and verification procedure](../v7/payment.md). Bind
   authorize(intent, project, cents) locally before accepting deliveries. Use a
   test-only Connect endpoint and pass unchanged bytes plus the Stripe-Signature
   value to receive. Never infer permission to credit from API observations.
   The inherited receiver checks one v1 signature and timestamp before mapping
   identifiers. Omitted refund livemode is accepted only under the test-mode
   event or the restricted read with a verified test intent. Each identifier
   maps to a deterministic synthetic alias. The raw payload stays outside the
   database. Signed events are still bound to the original body digest.
3. Call refresh(intent) to read a payment intent, its refunds and disputes.
   The USD profile allows 1–1,000 cents per intent. Each list must fit one
   100-item page. Unsupported states, partial lists or mismatched identities
   fail closed. Eligible transient errors get at most three attempts per GET.
   A new import reserves a sequence before I/O. Only the newest requested
   sequence counts, even if an older request finishes later. A failed request
   leaves the observation pending until a fresh refresh succeeds.
4. Call compare(intent) again after delayed signed events or restart. It replays
   wallet receipts against the stored observation inside one SQLite transaction.
   Missing notifications remain pending. An extra local object or different
   amount is a conflict. Retry rejected out-of-order notifications using a fresh
   signed delivery after prerequisites arrive. Re-read provider state when
   either side advances. Inspect sandbox_imports, test_deliveries, test_objects
   and Simulator.history(project) for the observation and settlement history.
   Protect the database as trusted state. Digests detect accidental changes.

The imported statement records per-intent gross cents, successful refunds and
dispute phases. A match describes those observations only. A pending dispute
can match while the wallet is frozen. Three API reads can span a state change.
No result authorizes collection or release. The simulator supplies local
entitlements and consent transitions. Automatic entitlement synchronization,
multi-signature rotation, a production ingress, provider fees, payouts and
bank reconciliation remain open. Hosted qualification requires a separately
authorized test account and endpoint with pinned provider API behavior.

The optional subscription(intent, customer, subscription) GET records trial, active, past-due and terminal state transitions. Bind these three identifiers from the trusted operator's test order. A failed observation cannot establish a permanent binding. Accept only the newest attempt with unchanged consent. The test includes correction of a wrong customer after restart. The observation grants no service entitlement and never moves money.
