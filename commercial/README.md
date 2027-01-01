# W10 offline commercial rehearsal

Run `python -B -m unittest commercial.test_adapter -v` from the repository root. Python standard library only. The five synthetic projects test W10 / R048 without network, processor credentials, customer data, invitations, or charges. No link to control-plane admission or its balances. Keep the disposable database outside the checkout.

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
- `dispute` freezes only the affected project and releases its hold. `appeal` then `clear` simulate favorable human review. No actual dispute accounting or automatic reversal. Refunds remain available during review.

Before pilot use require W17, independent approval, hosted provider sandbox tests for signed event identity, delayed settlement and chargebacks, per-payment reconciliation, verified consent records, abuse controls, metering integration, human appeals, tax and legal review. This local simulation cannot qualify those gates.
