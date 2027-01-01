"""Offline Stripe-style test events. Only synthetic IDs and a private .sim ledger."""
import hashlib
import hmac
import json
import re
import time

from .adapter import PROJECTS


def require(ok, reason="invalid test event"):
    if not ok:
        raise ValueError(reason)


def unique(items):
    obj = dict(items)
    require(len(items) == len(obj))
    return obj


def identifier(value, prefix):
    require(type(value) is str and re.fullmatch(prefix + r"_test_[A-Za-z0-9]{1,64}", value))
    return value


def amount(value):
    require(type(value) is int and 1 <= value <= 1000)
    return value


class TestWebhook:
    """One offline test account per simulator. Operator binds intents before delivery."""
    __test__ = False

    def __init__(self, sim, account, secret, clock=time.time):
        require(type(secret) is bytes and len(secret) >= 32)
        self.sim, self.secret, self.clock = sim, secret, clock
        self.account = identifier(account, "acct")
        with sim._transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS test_processor(slot INTEGER PRIMARY KEY, account TEXT)")
            db.execute("INSERT OR IGNORE INTO test_processor VALUES(1,?)", (self.account,))
            require(db.execute("SELECT account FROM test_processor WHERE slot=1").fetchone() == (self.account,))
            db.execute("""CREATE TABLE IF NOT EXISTS test_orders(intent TEXT PRIMARY KEY, project TEXT NOT NULL,
                       cents INTEGER NOT NULL, acceptance INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS test_objects(id TEXT PRIMARY KEY, intent TEXT NOT NULL,
                       cents INTEGER NOT NULL, event INTEGER NOT NULL, at INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS test_deliveries(id TEXT PRIMARY KEY,
                       digest TEXT NOT NULL, object_id TEXT NOT NULL)""")

    def authorize(self, intent, project, cents):
        """Trusted local call only. Never populate orders from an incoming notification."""
        identifier(intent, "pi")
        require(project in PROJECTS)
        amount(cents)
        with self.sim._transaction() as db:
            wallet = self.sim.replay(db, project)
            require(wallet.acceptance and wallet.verified and wallet.review == "open"
                    and not wallet.contested and not wallet.shortfall, "inactive wallet")
            db.execute("INSERT OR IGNORE INTO test_orders VALUES(?,?,?,?)",
                       (intent, project, cents, wallet.acceptance))
            require(db.execute("SELECT project,cents,acceptance FROM test_orders WHERE intent=?", (intent,)).fetchone()
                    == (project, cents, wallet.acceptance), "order conflict")

    @staticmethod
    def _balance(db, intent):
        refunded = lost = pending = 0
        for oid, cents in db.execute("SELECT id,cents FROM test_objects WHERE intent=?", (intent,)):
            if oid.startswith("re_"):
                refunded += cents
            elif oid.endswith("/needs_response"):
                pending += cents
            elif oid.endswith("/won"):
                pending -= cents
            elif oid.endswith("/lost"):
                pending -= cents
                lost += cents
        return refunded, lost, pending

    def reconcile(self, intent, expected_refunds):
        """Compare a trusted test statement {refund ID: cents} with signed notifications."""
        identifier(intent, "pi")
        require(type(expected_refunds) is dict)
        for key, cents in expected_refunds.items():
            identifier(key, "re")
            amount(cents)
        with self.sim._transaction() as db:
            order = db.execute("SELECT project,cents FROM test_orders WHERE intent=?", (intent,)).fetchone()
            require(order, "unknown order")
            project, total = order
            history = []
            self.sim.replay(db, project, history)
            by_event = {row["event"]: row for row in history}
            actual, audit = {}, []
            settled = False
            for oid, cents, event, at in db.execute(
                    "SELECT id,cents,event,at FROM test_objects WHERE intent=? ORDER BY event DESC", (intent,)):
                if oid == intent:
                    require(cents == total)
                    settled = True
                    action = "settle"
                elif oid.startswith("re_"):
                    actual[oid] = cents
                    action = "provider-refund"
                else:
                    action = {"needs_response": "case-open", "won": "case-won",
                              "lost": "case-lost"}[oid.split("/")[1]]
                row = by_event.get(event)
                deliveries = db.execute("SELECT id,digest FROM test_deliveries WHERE object_id=? ORDER BY id",
                                        (oid,)).fetchall()
                require(deliveries and row and row["status"] == "ok"
                        and row["request"] == [action, at, cents * 10000, 0], "ledger mismatch")
                audit.append(dict(object=oid, event=event, cents=cents, deliveries=deliveries))
            refunded, lost, pending = self._balance(db, intent)
            require(settled and 0 <= pending <= total - refunded - lost, "unsettled or inconsistent")
            return dict(account=self.account, intent=intent, project=project, settled=total,
                        refunded=refunded, lost=lost, pending=pending, net=total-refunded-lost,
                        matched=actual == expected_refunds, refunds=actual, audit=audit)

    def receive(self, raw, signature):
        now = int(self.clock())
        require(type(raw) is bytes and 0 < len(raw) <= 65536 and type(signature) is str)
        match = re.fullmatch(r"t=([0-9]{1,12}),v1=([0-9a-f]{64})", signature)
        require(match and abs(now - int(match[1])) <= 300, "expired or malformed signature")
        signed = match[1].encode("ascii") + b"." + raw
        require(hmac.compare_digest(hmac.digest(self.secret, signed, "sha256").hex(), match[2]),
                "bad signature")
        try:
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
            return self._apply(data, hashlib.sha256(raw).hexdigest(), now)
        except (KeyError, TypeError, RecursionError) as exc:
            raise ValueError("invalid test event") from exc

    def _apply(self, data, digest, now):
        require(data["object"] == "event" and data["account"] == self.account and data["livemode"] is False)
        event = identifier(data["id"], "evt")
        obj = data["data"]["object"]
        require(obj["livemode"] is False and obj["currency"] == "usd")
        kind, status = data["type"], obj["status"]
        if kind in ("charge.dispute.created", "charge.dispute.closed"):
            require(obj["object"] == "dispute")
            case = identifier(obj["id"], "dp")
            intent = identifier(obj["payment_intent"], "pi")
            cents = amount(obj["amount"])
            if kind == "charge.dispute.created":
                require(status == "needs_response")
                action = "case-open"
            else:
                require(status in ("won", "lost"))
                action = "case-" + status
            oid = case + "/" + status
        elif kind == "payment_intent.succeeded":
            require(status == "succeeded")
            require(obj["object"] == "payment_intent")
            oid = intent = identifier(obj["id"], "pi")
            cents = amount(obj["amount_received"])
            action = "settle"
        else:
            require(kind in ("refund.created", "refund.updated") and obj["object"] == "refund"
                    and status == "succeeded")
            oid = identifier(obj["id"], "re")
            intent = identifier(obj["payment_intent"], "pi")
            cents = amount(obj["amount"])
            action = "provider-refund"

        with self.sim._transaction() as db:
            order = db.execute("SELECT project,cents,acceptance FROM test_orders WHERE intent=?", (intent,)).fetchone()
            require(order and (action != "settle" or cents == order[1]), "unmatched order")
            project, total, acceptance = order
            prior = db.execute("SELECT digest,object_id FROM test_deliveries WHERE id=?", (event,)).fetchone()
            require(not prior or prior == (digest, oid), "delivery conflict")
            saved = db.execute("SELECT intent,cents,event,at FROM test_objects WHERE id=?", (oid,)).fetchone()
            require(not prior or saved, "missing object")
            if saved:
                require(saved[:2] == (intent, cents), "object conflict")
                number, now = saved[2:]
                require(db.execute("SELECT 1 FROM events WHERE project=? AND event=?", (project, number)).fetchone(),
                        "missing settlement")
            else:
                if action == "settle":
                    require(self.sim.replay(db, project).acceptance == acceptance, "consent changed")
                else:
                    paid = db.execute("SELECT cents FROM test_objects WHERE id=? AND intent=?", (intent, intent)).fetchone()
                    require(paid == (total,), "payment not settled")
                    if action in ("provider-refund", "case-open"):
                        refunded, lost, pending = self._balance(db, intent)
                        require(refunded + lost + pending + cents <= total, "refund exceeds payment or dispute limit")
                    else:
                        opened = db.execute("SELECT intent,cents FROM test_objects WHERE id=?",
                                            (case + "/needs_response",)).fetchone()
                        require(opened == (intent, cents), "unmatched dispute")
                        require(not db.execute("SELECT 1 FROM test_objects WHERE id IN (?,?)",
                                               (case + "/won", case + "/lost")).fetchone(), "already closed")
                number = db.execute("SELECT coalesce(min(event),1000000000001)-1 FROM events "
                                    "WHERE project=? AND event>=900000000000", (project,)).fetchone()[0]
                require(number >= 900000000000, "processor event range exhausted")
                db.execute("INSERT INTO test_objects VALUES(?,?,?,?,?)", (oid, intent, cents, number, now))
            receipt = self.sim._post(project, number, action, now, cents * 10000, 0, None, transaction=db)
            require(receipt["status"] == "ok", receipt["status"])
            if not prior:
                db.execute("INSERT INTO test_deliveries VALUES(?,?,?)", (event, digest, oid))
            return receipt
