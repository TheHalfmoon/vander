"""Read-only Stripe Connect test profile. No API operations that move funds."""
from hashlib import sha256
import http.client
import json
import re
import ssl
import time

from .webhook import TestWebhook, amount, require, unique


def _alias(prefix, raw_id):
    require(type(raw_id) is str and re.fullmatch(prefix + r"_[A-Za-z0-9]{1,128}", raw_id))
    return prefix + "_test_" + sha256(raw_id.encode("ascii")).hexdigest()


def _get(headers, resource):
    # Private paths below use only validated, alphanumeric identifiers.
    for delay in (0, .2, .5):
        if delay:
            time.sleep(delay)
        conn = http.client.HTTPSConnection("api.stripe.com", timeout=5,
                                           context=ssl.create_default_context())
        try:
            conn.request("GET", "/v1/" + resource, headers=headers)
            response = conn.getresponse()
            if response.status in (429, 500, 502, 503, 504):
                continue
            require(response.status == 200, "test provider refused query")
            require(response.headers.get_content_type() == "application/json"
                    and not response.headers.get("Content-Encoding"), "unexpected provider format")
            raw = response.read(262145)
            require(0 < len(raw) <= 262144 and response.length in (None, 0),
                    "invalid provider response length")
            value = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
            require(type(value) is dict)
            return value
        except ssl.SSLError:
            raise
        except (OSError, http.client.HTTPException):
            continue
        finally:
            conn.close()
    raise ConnectionError("test provider unavailable")


def _item(raw, kind, intent):
    require(type(raw) is dict and raw.get("object") == kind and raw.get("currency") == "usd")
    # The Stripe refund schema can omit livemode. The signed envelope or
    # authenticated test-account query and validated test intent supply it.
    require(raw.get("livemode", False if kind == "refund" else None) is False)
    require(raw.get("payment_intent") == intent)
    return _alias("re" if kind == "refund" else "dp", raw.get("id")), amount(raw.get("amount"))


def _statement(headers, intent, cents):
    payment = _get(headers, "payment_intents/" + intent)
    require(payment.get("object") == "payment_intent" and payment.get("id") == intent
            and payment.get("livemode") is False and payment.get("currency") == "usd"
            and amount(payment.get("amount")) == cents, "invalid test payment")
    if payment.get("status") == "processing":
        return {}
    require(payment.get("status") == "succeeded" and amount(payment.get("amount_received")) == cents,
            "unsupported payment state")
    expected = {_alias("pi", intent): cents}
    exposure = 0
    for kind in ("refund", "dispute"):
        page = _get(headers, kind + "s?payment_intent=" + intent + "&limit=100")
        require(page.get("object") == "list" and page.get("has_more") is False
                and type(page.get("data")) is list and len(page["data"]) <= 100,
                "incomplete test statement")
        for item in page["data"]:
            key, value = _item(item, kind, intent)
            status = item.get("status")
            if kind == "refund":
                require(status == "succeeded", "unresolved refund")
                require(key not in expected)
                expected[key] = value
                exposure += value
            else:
                require(status in ("needs_response", "won", "lost"), "unresolved dispute")
                require(key + "/needs_response" not in expected)
                expected[key + "/needs_response"] = value
                expected[key + "/" + status] = value
                if status != "won":
                    exposure += value
    require(exposure <= cents, "inconsistent statement")
    return expected


class StripeSandbox(TestWebhook):
    """One restricted test key, connected account and dedicated .sim database."""
    def __init__(self, sim, account, secret, restricted_key, *, sandbox, clock=time.time):
        require(sandbox is True and type(restricted_key) is str
                and re.fullmatch(r"rk_test_[A-Za-z0-9]{16,200}", restricted_key),
                "restricted sandbox key required")
        super().__init__(sim, _alias("acct", account), secret, clock)
        self._headers = {"Authorization": "Bearer " + restricted_key, "Stripe-Account": account,
                         "Accept": "application/json"}
        with sim._transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS sandbox_imports(
                seq INTEGER PRIMARY KEY, intent TEXT NOT NULL, requested INTEGER NOT NULL,
                completed INTEGER, statement TEXT, fingerprint TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS sandbox_latest ON sandbox_imports(intent,seq)")

            db.execute("""CREATE TABLE IF NOT EXISTS sandbox_subscriptions(
                seq INTEGER PRIMARY KEY, subscription TEXT NOT NULL, intent TEXT NOT NULL,
                customer TEXT NOT NULL, requested INTEGER NOT NULL, state TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS sub_latest ON sandbox_subscriptions(subscription,seq)")

    def subscription(self, intent, customer, subscription):
        """Trusted operator binds the subscription and observes provider state only."""
        key = _alias("pi",intent)
        subject = _alias("cus",customer)
        sub = _alias("sub",subscription)
        with self.sim._transaction() as db:
            order = db.execute("SELECT project,acceptance FROM test_orders WHERE intent=?", (key,)).fetchone()
            require(order,"unknown order")
            wallet = self.sim.replay(db,order[0])
            require(wallet.acceptance==order[1] and wallet.consent,"consent changed")
            existing = db.execute("""SELECT intent,customer FROM sandbox_subscriptions
                WHERE subscription=? AND state IS NOT NULL ORDER BY seq DESC LIMIT 1""",(sub,)).fetchone()
            require(not existing or existing==(key,subject),"binding conflict")
            seq = db.execute("INSERT INTO sandbox_subscriptions VALUES(NULL,?,?,?,?,NULL)",
                             (sub,key,subject,int(self.clock()))).lastrowid
        obj = _get(self._headers,"subscriptions/"+subscription)
        state = obj.get("status")
        require(obj.get("id")==subscription and obj.get("object")=="subscription"
                and obj.get("livemode") is False and obj.get("customer")==customer
                and state in ("trialing","active","past_due","unpaid","paused","incomplete",
                              "incomplete_expired","canceled"),"invalid subscription")
        with self.sim._transaction() as db:
            wallet = self.sim.replay(db,order[0])
            require(wallet.acceptance==order[1] and wallet.consent,"consent changed")
            require(db.execute("SELECT max(seq) FROM sandbox_subscriptions WHERE subscription=?",
                               (sub,)).fetchone()==(seq,),"superseded")
            prior = db.execute("""SELECT state FROM sandbox_subscriptions WHERE subscription=?
                    AND state IS NOT NULL ORDER BY seq DESC LIMIT 1""",(sub,)).fetchone()
            require(not prior or prior[0] not in ("canceled","incomplete_expired") or state==prior[0],
                    "terminal subscription")
            db.execute("UPDATE sandbox_subscriptions SET state=? WHERE seq=?",(state,seq))
            return dict(previous=prior[0] if prior else None,status=state,sequence=seq,collectible=False)

    def authorize(self, intent, project, cents):
        super().authorize(_alias("pi", intent), project, cents)

    def _apply(self, data, digest, now):
        # TestWebhook.receive authenticates the unchanged body before this mapping.
        data["account"] = _alias("acct", data["account"])
        data["id"] = _alias("evt", data["id"])
        obj = data["data"]["object"]
        kind = obj["object"]
        if kind == "payment_intent":
            obj["id"] = _alias("pi", obj["id"])
        else:
            require(kind in ("refund", "dispute"))
            obj["id"], _ = _item(obj, kind, obj["payment_intent"])
            obj["payment_intent"] = _alias("pi", obj["payment_intent"])
            obj.setdefault("livemode", False)
        return super()._apply(data, digest, now)

    def refresh(self, intent):
        key = _alias("pi", intent)
        with self.sim._transaction() as db:
            order = db.execute("SELECT cents FROM test_orders WHERE intent=?", (key,)).fetchone()
            require(order, "unknown order")
            # Publish the attempt before network I/O. On interruption or failure
            # an older matching statement cannot stand in for this observation.
            seq = db.execute("INSERT INTO sandbox_imports(intent,requested) VALUES(?,?)",
                             (key, int(self.clock()))).lastrowid
        expected = _statement(self._headers, intent, order[0])
        normalized = json.dumps(expected, sort_keys=True, separators=(",", ":"))
        with self.sim._transaction() as db:
            db.execute("UPDATE sandbox_imports SET completed=?,statement=?,fingerprint=? WHERE seq=?",
                       (int(self.clock()), normalized, sha256(normalized.encode()).hexdigest(), seq))
        return self.compare(intent)

    def compare(self, intent):
        """Compare the latest requested observation to a current atomic ledger snapshot."""
        key = _alias("pi", intent)
        with self.sim._transaction() as db:
            latest = db.execute("""SELECT seq,completed,statement,fingerprint FROM sandbox_imports
                WHERE intent=? ORDER BY seq DESC LIMIT 1""", (key,)).fetchone()
            require(latest, "no statement")
            seq, observed, raw, fingerprint = latest
            result = dict(sequence=seq, observed=observed, digest=fingerprint, status="pending",
                          collectible=False)
            if raw is None:
                return result
            require(sha256(raw.encode()).hexdigest() == fingerprint, "damaged import")
            expected = json.loads(raw, object_pairs_hook=unique)
            if not expected:
                return result
            project, cents = db.execute("SELECT project,cents FROM test_orders WHERE intent=?",
                                        (key,)).fetchone()
            require(expected.get(key) == cents)
            history = []
            self.sim.replay(db, project, history)
            receipts = {r["event"]: r for r in history}
            actual = {}
            for oid, value, number, at in db.execute(
                    "SELECT id,cents,event,at FROM test_objects WHERE intent=?", (key,)):
                receipt = receipts.get(number)
                action = ("settle" if oid == key else "provider-refund" if oid.startswith("re_")
                          else "case-" + oid.split("/")[1].replace("needs_response", "open"))
                require(receipt and receipt["status"] == "ok"
                        and receipt["request"] == [action, at, value * 10000, 0]
                        and db.execute("SELECT 1 FROM test_deliveries WHERE object_id=?", (oid,)).fetchone(),
                        "inconsistent receipt")
                actual[oid] = value
            if actual == expected:
                result["status"] = "matched"
            elif any(expected.get(oid) != value for oid, value in actual.items()):
                result["status"] = "conflict"
            return dict(result, missing=sorted(expected.keys() - actual.keys()))
