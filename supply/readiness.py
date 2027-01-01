"""Private patch drill. No ability to authorize production deployments."""
import hashlib
import json
from pathlib import Path
import re

from runtime.deploy import Operation, check


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def inventory():
    root = Path(__file__).parent
    raw = (root / "runtime.spdx.json").read_bytes()
    packages = json.loads(raw)["packages"]
    lock = json.loads((root / "components.lock.json").read_bytes())
    return dict(sbom=digest(raw), components=sorted(p["SPDXID"] for p in packages)+["Vander-Control-Wire"],
                wire=digest((root.parent/"control/wire.py").read_bytes()),
                vmm=lock["tag"], archive=lock["sha256"])


def message(record):
    return b"vander-patch-drill-v1\n" + json.dumps(record, sort_keys=True, separators=(",", ":")).encode()


def audit(fleet, incident_db, *, advisory, component, due_ns, now_ns):
    """Read quiescent SQLite fixtures. Require an external anchor for later comparison."""
    inv = inventory()
    check(component in inv["components"] and re.fullmatch("[A-Z0-9-]{1,48}", advisory),
          "unknown advisory or package")
    check(type(due_ns) is int and type(now_ns) is int and min(due_ns, now_ns) > 0, "clock")
    db = fleet.db
    events = []
    previous = 0
    for revision, at, raw, signature, receipt in db.execute("SELECT * FROM fleet_events ORDER BY revision"):
        op = Operation(**json.loads(raw.split(b"\n", 1)[1]))
        check(op.message() == raw and op.fleet == fleet.fleet and revision == op.revision == len(events)+1
              and previous <= at <= now_ns and 0 < op.until_ns-at <= 60*10**9, "invalid chronology")
        previous = at
        fleet._verify(fleet.owners[op.owner], signature, raw)
        if op.action == "confirm":
            fleet._verify(fleet.hosts[op.host, op.boot], receipt, b"installed-and-empty\n"+raw)
        else:
            check(receipt is None, "unexpected receipt")
        payload = db.execute("SELECT data FROM packages WHERE digest=?", (op.digest,)).fetchone()
        check(payload and digest(payload[0]) == op.digest, "changed release")
        events.append(dict(revision=revision, at=at, action=op.action, release=op.digest,
                           request=digest(raw), approval=digest(signature),
                           receipt=digest(receipt) if receipt else None))
    check(events and events[0]["action"] == "bootstrap", "missing baseline")
    current, target, draining = db.execute("SELECT stable,target,draining FROM rollout").fetchone()
    states = dict(incident_db.execute("SELECT state,count(*) FROM incidents GROUP BY state"))
    holds = []
    workers = set(db.execute("SELECT name,boot FROM workers WHERE draining=0"))
    versions = list(db.execute("SELECT host,boot,owner,digest FROM versions"))
    if (target or draining or not workers or workers != set(fleet.hosts)
            or workers != {(host, boot) for host, boot, _, _ in versions}
            or any(owner != op.owner or version != current for _, _, owner, version in versions)):
        holds.append("rollout")
    if not states or set(states) != {"reinstated"}:
        holds.append("incident-review")
    actions = [e["action"] for e in events]
    steps = ("upgrade", "confirm", "finish", "rollback", "confirm", "finish")
    index = 0
    for action in actions:
        if index < len(steps) and action == steps[index]:
            index += 1
    if index < len(steps) or current != events[0]["release"] or events[-1]["action"] != "finish":
        holds.append("recovery-drill")
    if now_ns >= due_ns:
        holds.append("review-overdue")
    return dict(inventory=inv, advisory=advisory, component=component, due_ns=due_ns,
                observed_ns=now_ns, incidents=states, events=events, active=current,
                rehearsal_holds=holds, patch_status="open", production="HOLD")


def verify(record, signature, reviewer, trusted_digest):
    raw = message(record)
    check(digest(raw) == trusted_digest, "wrong checkpoint")
    reviewer.verify(signature, raw)
    return record["production"] == "HOLD" and not record["rehearsal_holds"]
