"""Synthetic, offline W10 events. No provider credentials or real identities."""
import json
import sqlite3
from contextlib import closing, contextmanager, nullcontext
from dataclasses import asdict, dataclass
from pathlib import Path

TRIAL = 2_000_000  # micro-USD
MONTH = 30 * 86400
FEE = 1_000_000  # test fixture only
PROJECTS = tuple(f"test-{n}" for n in range(1, 6))
PROVIDER = {"provider-refund", "case-open", "case-won", "case-lost"}
MONEY = {"settle", "refund", "reserve", "finish"} | PROVIDER
ACTIONS = MONEY | {"consent-v1", "consent-v2", "terms-v2", "withdraw", "verify", "decline", "trial",
                   "subscribe", "cancel", "dispute", "appeal", "clear"}


@dataclass
class Wallet:
    at: int = 0
    consent: bool = False
    version: int = 1
    acceptance: int = 0
    contested: int = 0
    chargebacks: int = 0
    shortfall: int = 0
    verified: bool = False
    review: str = "open"
    granted: int = 0
    promo: int = 0
    paid: int = 0
    settled: int = 0
    refunded: int = 0
    usage: int = 0
    fees: int = 0
    until: int = 0
    held: int = 0
    job: int = 0
    deadline: int = 0
    completed: int = 0

    def apply(self, event, action, at, amount, job):
        if at < self.at:
            return "stale"
        self.at = at
        if self.held and at >= self.deadline:
            self.release()  # no metered work was finalized in this simulation
        if action == "terms-v2" and self.version == 2:
            return "already-current"
        if action in ("withdraw", "terms-v2"):
            if action == "terms-v2":
                self.version = 2
            self.consent = False
            self.acceptance = 0
            self.verified = False
            self.until = 0
            self.release()
        elif action == "case-open":
            self.contested += amount
            self.release()
        elif action in ("case-won", "case-lost"):
            if amount > self.contested:
                return "invalid-transition"
            self.contested -= amount
            if action == "case-lost":
                recovered = min(amount, self.paid)
                self.paid -= recovered
                self.chargebacks += amount
                self.shortfall += amount - recovered
                self.until = 0
        elif action == "dispute":
            self.review = "disputed"
            self.release()
        elif action == "appeal" and self.review == "disputed":
            self.review = "appealed"
        elif action == "clear" and self.review == "appealed":
            self.review = "open"
        elif action == "cancel":
            self.until = 0
        elif action == "provider-refund":
            self.release()
            recovered = min(amount, self.paid)
            self.paid -= recovered
            self.refunded += amount
            self.shortfall += amount - recovered
            if self.shortfall:
                self.until = 0
        elif action == "refund":
            if self.held or amount > self.paid:
                return "unavailable"
            self.paid -= amount
            self.refunded += amount
        elif self.review != "open" or self.contested or self.shortfall:
            return "suspended"
        elif action in ("consent-v1", "consent-v2"):
            if action != f"consent-v{self.version}":
                return "wrong-version"
            if not self.consent:
                self.acceptance = event
            self.consent = True
        elif not self.consent:
            return "consent-required"
        elif action in {"verify", "decline"}:
            self.verified = action == "verify"
            if not self.verified:
                self.release()
                return "declined"
        elif action == "trial" and self.granted:
            return "already-granted"
        elif not self.verified:
            return "verification-required"
        elif action == "trial":
            self.granted = self.promo = TRIAL
        elif action == "settle":
            if self.settled + amount > 10_000_000:
                return "exposure-limit"
            self.settled += amount
            self.paid += amount
        elif action == "subscribe":
            if self.until > at or self.held or self.paid < FEE:
                return "unavailable"
            self.paid -= FEE
            self.fees += FEE
            self.until = at + MONTH
        elif action == "reserve":
            if self.held or amount > self.promo + self.paid:
                return "unavailable"
            self.held, self.job, self.deadline = amount, event, at + 3600
        elif action == "finish":
            if job != self.job or amount > self.held:
                return "invalid-hold"
            promo = min(self.promo, amount)
            self.promo -= promo
            self.paid -= amount - promo
            self.usage += amount
            self.completed += 1
            self.release()
        else:
            return "invalid-transition"
        return "ok"

    def release(self):
        self.held = self.job = self.deadline = 0

    def snapshot(self):
        total = self.granted + self.settled
        if total + self.shortfall != (self.promo + self.paid + self.usage + self.fees
                                     + self.refunded + self.chargebacks):
            raise RuntimeError("unbalanced ledger")
        return dict(asdict(self), available=self.promo + self.paid - self.held,
                    subscribed=self.until > self.at)


class Simulator:
    def __init__(self, path):
        self.path = Path(path).resolve()
        if self.path.suffix != ".sim":
            raise ValueError("use a dedicated .sim file")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY, project TEXT, event INTEGER,
                request TEXT, receipt TEXT, UNIQUE(project,event))""")
            db.execute("""CREATE TABLE IF NOT EXISTS handoffs (
                task TEXT PRIMARY KEY, project TEXT NOT NULL, event INTEGER NOT NULL,
                job INTEGER NOT NULL, fingerprint TEXT NOT NULL,
                UNIQUE(project,event), UNIQUE(project,job))""")

    def post(self, project, event, action, at, amount=0, job=0):
        """Use a fixed synthetic clock in seconds and integer micro-USD."""
        if action in PROVIDER:
            raise ValueError("signed provider notification required")
        return self._post(project, event, action, at, amount, job, None)

    def history(self, project):
        """Return verified consent decisions, declines and economic events in commit order."""
        if project not in PROJECTS:
            raise ValueError("unknown project")
        with self._transaction() as db:
            records = []
            self.replay(db, project, records)
            return records

    @staticmethod
    def replay(db, project, records=None):
        state = Wallet()
        for prior_id, raw, receipt in db.execute(
                "SELECT event,request,receipt FROM events WHERE project=? ORDER BY seq", (project,)):
            prior = json.loads(receipt)
            request = json.loads(raw)
            status = state.apply(prior_id, *request)
            if (prior_id != prior["event"] or project != prior["project"]
                    or status != prior["status"] or state.snapshot() != prior["wallet"]):
                raise RuntimeError("replay mismatch")
            if records is not None:
                records.append(dict(prior, request=request))
        return state

    @contextmanager
    def _transaction(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _post(self, project, event, action, at, amount, job, binding, *, transaction=None):
        if (project not in PROJECTS or action not in ACTIONS
                or any(type(n) is not int or not 0 <= n <= 10**12
                       for n in (event, at, amount, job))
                or event == 0 or (job > 0) != (action == "finish")
                or (action not in MONEY and amount)
                or (action in MONEY - {"finish"} and not amount)):
            raise ValueError("invalid synthetic input")
        request = json.dumps([action, at, amount, job])
        with self._transaction() if transaction is None else nullcontext(transaction) as db:
            old = db.execute("SELECT request,receipt FROM events WHERE project=? AND event=?",
                             (project, event)).fetchone()
            if binding:
                task, fingerprint = binding
                saved = db.execute("SELECT project,event,job,fingerprint FROM handoffs WHERE task=?",
                                   (task,)).fetchone()
                if bool(old) != bool(saved) or (saved and saved != (project,event,job,fingerprint)):
                    raise ValueError("immutable receipt conflict")
            if old:
                if old[0] != request:
                    raise ValueError("event conflict")
            state = self.replay(db, project)
            if old:
                return json.loads(old[1])
            status = state.apply(event, action, at, amount, job)
            if binding:
                if status != "ok":
                    raise ValueError(status)
                db.execute("INSERT INTO handoffs VALUES(?,?,?,?,?)",
                           (task, project, event, job, fingerprint))
            out = dict(event=event, project=project, status=status, wallet=state.snapshot())
            db.execute("INSERT INTO events(project,event,request,receipt) VALUES(?,?,?,?)",
                       (project, event, request, json.dumps(out)))
            return out
