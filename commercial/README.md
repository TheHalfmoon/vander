# W10 offline commercial rehearsal

Run `python -B -m unittest commercial.test_adapter commercial.test_handoff -v` from the repository root. Python standard library only. The five synthetic projects test W10 / R048 without network, processor credentials, customer data, invitations, or charges. Keep the disposable database outside the checkout.

## Signed test notifications

Run `python -B -m unittest -v commercial.test_webhook` for the offline [processor adapter](webhook.py). The tests generate a temporary signing secret, sign exact JSON bytes and reject socket creation. Use a separate private .sim file per synthetic account. After consent and verification, construct TestWebhook with the simulator, synthetic account ID, secret bytes and clock. Use authorize to bind each synthetic payment intent to a project and exact USD cents before delivery. This trusted local step cannot be delegated to webhook metadata.

Pass the original bytes and a Stripe-style `t=...,v1=...` signature to receive. The test profile accepts one HMAC-SHA256 signature over the decimal timestamp, a dot and the unchanged body within five minutes. Both envelope and object must explicitly have livemode false. Payment and refund notifications require succeeded status. See the [dispute, consent and reconciliation guide](../engineering/v7/payment.md) for the full test profile. One cent credits 10,000 micro-USD. A successful notification, its provider object binding and the wallet event commit together. Keep local event numbers below 900,000,000,000 to avoid the processor range.

Retries return the original receipt. Refunds require the original settled intent and cannot exceed its remaining amount. Confirmed refunds release holds and suspend further spending on a shortfall. A rejected delivery leaves no committed notification. Retry after ordering issues are resolved and reconcile other failures manually. No HTTP listener, processor API connection, outgoing refund, actual money movement or live provider certification is included.

## Import a local task receipt

After the synthetic reserve below, replace the example finish with `commercial.handoff.finish_trial(sim, service, token, job=4, event=5, at=6)`. Pass a trusted local SQLite-backed control.service.Service instance and a read-scoped task credential. The [integration tests](test_handoff.py) create a disposable service, run and terminate a task, issue a refund and import the resulting net amount. They verify a 12 micro-USD gross charge, 2 micro-USD refund and exactly one 10 micro-USD debit across eight concurrent imports.

The importer only maps demo-org / demo / demo-agent / demo-task to test-1. It reads identity and the completed receipt through the in-process service API, recomputes each period and checks the total. The SQLite transaction pins the complete identity and receipt digest, task, reservation and finish event. Every retry reauthenticates. A later refund, new attempt or changed binding requires manual reconciliation. Use one disposable wallet database per exercise. Keep the task quiescent while importing. No distributed transaction, live admission control, payment or automatic synchronization of later changes is provided. Synthetic callers and both local stores must be trusted.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from commercial.adapter import Simulator

with TemporaryDirectory() as tmp:
    sim = Simulator(Path(tmp) / "rehearsal.sim")
    for i, action in enumerate(["consent-v1", "verify", "trial"], 1):
        assert sim.post("test-1", i, action, i)["status"] == "ok"
    sim.post("test-1", 4, "reserve", 4, 500)
    print(sim.post("test-1", 5, "finish", 6, 300, job=4))
```

Use project names test-1 through test-5, positive integer event IDs, nondecreasing synthetic seconds and integer micro-USD. Each SQLite write locks before reading, validates the project's event history and commits the request and receipt together. Same ID and identical inputs return the historical receipt, including declines. Changed inputs conflict. Never treat a historical receipt as current permission. Replay is linear per request. Local database integrity and the caller's role are trusted. Keep the same code version when reopening.

- `consent-v1` models acceptance of synthetic usage terms. `withdraw` releases any reservation and blocks further use. `verify` and `decline` model hosted card outcomes. A decline removes verification.
- `trial` grants USD 2 once per verified project. `settle` simulates final payment with a USD 10 lifetime ceiling per project. `refund` can return unused settled credit only, with no active hold.
- `reserve` permits one concurrent job. `finish` references its event ID, debits actual usage up to the hold, consumes promo first and releases the remainder. Expiry at one hour releases unfinalized work on the next event. This assumes zero external work. A real outage would require confirmed stop and reconciliation.
- `subscribe` spends USD 1 of settled credit for a 30-day fixture entitlement. `cancel` ends it immediately. No automatic renewal, proration, fee refund or compute entitlement. These amounts are test inputs.
- `dispute` freezes only the affected project and releases its hold. `appeal` then `clear` simulate favorable human review. These actions cannot close a signed provider dispute. Refunds remain available during review subject to the processor cap.

Before pilot use require W17, independent approval, hosted provider sandbox tests for signed event identity, delayed settlement and chargebacks, per-payment reconciliation, verified consent records, abuse controls, metering integration, human appeals, tax and legal review. This local simulation cannot qualify those gates.
