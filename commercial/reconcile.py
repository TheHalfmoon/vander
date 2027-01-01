"""Read-only reconciliation of an archived statement against offline feeds."""
from collections import defaultdict
from datetime import date
import hashlib
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from control.evidence import body, history
from control.store import DEN, need

ROLES = ("meter", "processor", "prices")


def message(role, task, version, record):
    return b"vander-offline-reconciliation-v1\0" + body([role, task, version, record])


def authenticate(keys, role, task, version, envelope):
    need(type(envelope) is dict and set(envelope) == {"data", "signature"}, 400, "FORMAT")
    record = envelope["data"]
    need(type(record) is dict and type(envelope["signature"]) is bytes, 400, "FORMAT")
    try:
        Ed25519PublicKey.from_public_bytes(keys[role]).verify(
            envelope["signature"], message(role, task, version, record))
    except (ValueError, InvalidSignature):
        need(False, 403, "SOURCE")
    return record


def reconcile(service, task, version, statement_key, keys, prices, events):
    """Caller pins three independent public keys. No mutation, collection or credit."""
    need(type(version) is int and version > 0 and set(keys) == set(ROLES))
    need(all(type(k) is bytes and len(k) == 32 for k in keys.values())
         and len(set(keys.values())) == 3, 403, "KEYS")
    statement = history(service, task, version, statement_key)
    data = statement["data"]
    receipt = data["receipt"]
    tariff = authenticate(keys, "prices", task, version, prices)
    rates = {k: receipt[k] for k in ("tariff", "cpu_u_per_hour", "ram_u_per_gib_hour",
                                    "stored_u_per_gib_hour")}
    need(set(tariff) == {"from", "until", "rates"} and body(rates) == body(tariff["rates"]),
         409, "TARIFF")
    start, end = (date.fromisoformat(tariff[k]) for k in ("from", "until"))
    need(start < end, 409, "TARIFF")
    stored = {s["box"]: s["storage"] for s in data.get("meter", []) if s["action"] == "stop"}
    credits = defaultdict(dict)
    for row in data["credits"]:
        credits[row["reversal"]][row["original"]] = row["amount"]
    required = {}
    for e in data["entries"]:
        need(start <= date.fromisoformat(e["day"]) < end, 409, "TARIFF_DATE")
        ref = e["id"]
        common = dict(id=ref, box=e["box"], day=e["day"])
        if e["reason"] not in ("start", "refund"):
            required["meter", ref] = dict(common, cpu=e["cpu"], ram=e["ram"],
                stored=stored.get(e["box"], 0), backend=data["backend"])
        if e["debit"]:
            required["processor", ref] = dict(common, amount=e["debit"], currency="USD-micro",
                status="succeeded", allocations=credits[ref], live=False)
    seen = {}
    ids = {}
    retries = 0
    totals = defaultdict(int)
    settled = 0
    for role, envelope in events:
        need(role in ("meter", "processor"), 400, "ROLE")
        row = authenticate(keys, role, task, version, envelope)
        need(set(row) == {"event", "value"} and type(row["event"]) is str
             and 0 < len(row["event"]) <= 128 and type(row["value"]) is dict, 400, "FORMAT")
        value = row["value"]
        need(type(value.get("id")) is str, 400, "FORMAT")
        index, identity = (role, value["id"]), (role, row["event"])
        need(index in required and body(required[index]) == body(value), 409, "MISMATCH")
        if identity in ids:
            need(ids[identity] == index, 409, "CONFLICT")
            retries += 1
            continue
        need(index not in seen, 409, "DUPLICATE")
        ids[identity] = index
        seen[index] = row
        if role == "processor":
            settled += value["amount"]
        else:
            totals[value["box"], value["day"]] += (
                value["cpu"] * 1024 * rates["cpu_u_per_hour"]
                + value["ram"] * rates["ram_u_per_gib_hour"]
                + value["stored"] * rates["stored_u_per_gib_hour"])
    missing = sorted(required.keys() - seen.keys())
    gross = sum(x // DEN for x in totals.values())
    if not missing:
        need(gross == sum(max(0, e["debit"]) for e in data["entries"])
             and settled == receipt["net_u"], 409, "TOTAL")
    fingerprint = hashlib.sha256(body([statement["mac"], tariff,
        [(k, seen[k]) for k in sorted(seen)]])).hexdigest()
    return dict(status="pending" if missing else "matched", missing=missing,
                retries=retries, gross_u=gross, settled_u=settled,
                digest=fingerprint, collectible=False)
