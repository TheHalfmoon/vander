"""Local operator workflow for the single-writer Firecracker development service."""
import hashlib
import hmac
import json
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from . import jobs, ledger_scan
from .store import DEN, Problem, need, uid

MAX_STEPS = 96
APPEAL_SECONDS = 300

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, target TEXT NOT NULL, reason TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('reported','suspended','confirmed','reinstated')));
CREATE INDEX IF NOT EXISTS incident_scope ON incidents(state,kind,target);
CREATE TABLE IF NOT EXISTS incident_appeals(
 incident TEXT PRIMARY KEY REFERENCES incidents, nonce TEXT NOT NULL,
 issued INTEGER NOT NULL, decision BLOB NOT NULL, signature BLOB);
CREATE TABLE IF NOT EXISTS incident_sessions(
 incident TEXT REFERENCES incidents, box TEXT REFERENCES vm_sessions,
 epoch TEXT NOT NULL, boot TEXT NOT NULL, scope TEXT, proof TEXT, gross_u INTEGER,
 PRIMARY KEY(incident,box));
"""


def blocked(db, task):
    return db.execute("""SELECT 1 FROM incidents WHERE state IN ('suspended','confirmed')
        AND ((kind='task' AND target=?) OR
             (kind='org' AND target=(SELECT org FROM tasks WHERE id=?))) LIMIT 1""",
        (task, task)).fetchone() is not None


def _authorize(vm, token):
    from .microvm import MicroVM
    from .sleep import DurableVM
    need(type(vm) in (MicroVM, DurableVM) and not vm.shutdown.is_set(), 409, "PROFILE")
    need(type(token) is str and token.isascii() and hmac.compare_digest(vm.owner, token),
         403, "OPERATOR")


def _case(db, case):
    row = db.execute("SELECT * FROM incidents WHERE id=?", (case,)).fetchone()
    need(row, 404, "INCIDENT")
    return row


def _transition(vm, db, case, state):
    db.execute("UPDATE incidents SET state=? WHERE id=?", (state, case))
    vm.audit(db, "owner", "incident-"+state, case)


def report(vm, token, kind, target, reason):
    _authorize(vm, token)
    need(kind in ("task", "org") and type(target) is str and
         reason in ("mining", "spam", "reputation", "fraud", "emergency"))
    with vm.tx() as db:
        query = "SELECT 1 FROM tasks WHERE id=?" if kind == "task" else "SELECT 1 FROM budgets WHERE id='org/'||?"
        need(db.execute(query, (target,)).fetchone(), 404, "TARGET")
        case = uid()
        db.execute("INSERT INTO incidents VALUES(?,?,?,?,'reported')", (case, kind, target, reason))
        vm.audit(db, "owner", "incident-reported", case)
        return case


def escalation_request(vm, token, case):
    """Generate a short-lived review request without transferring the operator token."""
    _authorize(vm, token)
    with vm.tx() as db:
        row = _case(db,case)
        need(row["state"]=="reported",409,"INCIDENT_STATE")
        return _escalation(vm,row,int(vm.clock()))


def _escalation(vm,row,issued):
    pin = getattr(vm,"_appeal_pin",None)
    need(pin,403,"REVIEW_DISABLED")
    need(type(issued) is int,400,"BAD_TIME")
    return json.dumps(dict(action="vander.incident.suspend.v1",case=dict(row),
                      reviewer=pin[1],instance=pin[2],issued=issued,expires=issued+APPEAL_SECONDS),
                      sort_keys=True,separators=(",",":")).encode()


def suspend(vm, token, case, *, escalation=None):
    """Snapshot every nonterminal session atomically with admission denial."""
    _authorize(vm, token)
    with vm.tx() as db:
        row = _case(db, case)
        if row["state"] in ("suspended", "confirmed"):
            return
        need(row["state"] == "reported", 409, "INCIDENT_STATE")
        if escalation is not None:
            issued, signature = escalation
            decision = _escalation(vm,row,issued)
            need(issued <= vm.clock() < issued+APPEAL_SECONDS and type(signature) is bytes
                 and len(signature)==64,403,"ESCALATION_INVALID")
            key,fingerprint,_ = vm._appeal_pin
            try:
                key.verify(signature,decision)
            except InvalidSignature as exc:
                raise Problem(403,"ESCALATION_INVALID") from exc
            vm.audit(db,"reviewer/"+fingerprint,"incident-escalated",case)
        db.execute("""INSERT INTO incident_sessions(incident,box,epoch,boot,scope)
            SELECT ?, b.id, v.epoch, v.boot, v.scope FROM boxes b JOIN tasks t ON t.id=b.task
            LEFT JOIN vm_sessions v ON v.box=b.id WHERE b.state!='TERMINATED'
            AND ((?='task' AND t.id=?) OR (?='org' AND t.org=?))""",
            (case, row["kind"], row["target"], row["kind"], row["target"]))
        _transition(vm, db, case, "suspended")


def _verify(vm, db, session):
    from .microvm import charge, latest
    bid = session["box"]
    box = db.execute("SELECT * FROM boxes WHERE id=?", (bid,)).fetchone()
    v = db.execute("SELECT * FROM vm_sessions WHERE box=?", (bid,)).fetchone()
    need(box["state"] == "TERMINATED", 409, "STOP_PENDING")
    need(v["epoch"] == session["epoch"] and v["boot"] == session["boot"] and
         (session["scope"] is None or session["scope"] == v["scope"]), 409, "SESSION_CHANGED")
    sample = latest(db, bid)
    if v["scope"]:
        need(vm.fenced(db, v), 409, "STOP_UNVERIFIED")
        proof = "guardian"
    else:
        need(not sample and not db.execute("SELECT 1 FROM jobs WHERE box=? AND lease IS NOT NULL",
                                           (bid,)).fetchone(), 409, "STOP_UNVERIFIED")
        proof = "never-launched"
    need(box["hold_day"] is None and bid not in vm.checkpoints and not jobs.active(db, bid)
         and not db.execute("SELECT 1 FROM files WHERE box=? UNION ALL SELECT 1 FROM sleepers WHERE box=?",
                            (bid, bid)).fetchone(), 409, "RECLAIM_PENDING")
    if hasattr(vm,"vault"):
        need(not db.execute("SELECT 1 FROM frozen WHERE box=? UNION ALL SELECT 1 FROM activity WHERE box=? "
                            "UNION ALL SELECT 1 FROM pending_sleep WHERE box=?", (bid,bid,bid)).fetchone(),409,"RECLAIM_PENDING")
    gross = 0
    entries = db.execute("SELECT * FROM journal WHERE box=? AND reason!='start'", (bid,)).fetchall()
    if sample and sample["action"] == "stop":
        gross = charge(vm, sample)//DEN
        need(sample["pids"] == 0 and len(entries) == 1 and entries[0]["id"] == "vm/"+bid
             and entries[0]["reason"] == vm.mode and entries[0]["cpu"] == sample["cpu"]
             and entries[0]["ram"] == sample["ram"] and entries[0]["debit"] == gross,
             409, "METER_MISMATCH")
    else:
        need(not entries and db.execute("""SELECT 1 FROM audit WHERE actor='controller'
            AND action='fenced-waiver' AND resource=?""", (bid,)).fetchone(), 409, "WAIVER_MISSING")
    moves = db.execute("SELECT seq,delta_hold,delta_spent FROM movements WHERE box=? ORDER BY seq",
                       (bid,)).fetchall()
    budget = vm.budget(db, "box/"+bid)
    need([tuple(m) for m in moves] == [(1, vm.hold, 0), (2, -vm.hold, gross)]
         and budget["held"] == 0 and budget["spent"] == gross, 409, "ACCOUNTING_MISMATCH")
    return v["scope"], proof, gross


def reconcile(vm, token, case):
    """Advance a bounded number of durable pages. Retry on a pending result."""
    _authorize(vm, token)
    with vm.tx() as db:
        need(_case(db,case)["state"] in ("suspended","confirmed"),409,"INCIDENT_STATE")
        ledger_scan.install(db)
    for _ in range(MAX_STEPS):
        with vm.tx() as db:
            if ledger_scan.advance(db):
                return
    raise Problem(409, "RECONCILIATION_PENDING")


def confirm(vm, token, case):
    """Retry after sweep if pending. Never release funds or infer a stop from elapsed time."""
    reconcile(vm, token, case)
    with vm.tx() as db:
        row = _case(db, case)
        need(row["state"] in ("suspended", "confirmed"), 409, "INCIDENT_STATE")
        for session in db.execute("SELECT * FROM incident_sessions WHERE incident=?", (case,)).fetchall():
            scope, proof, gross = _verify(vm, db, session)
            db.execute("""UPDATE incident_sessions SET scope=?,proof=?,gross_u=?
                WHERE incident=? AND box=?""", (scope, proof, gross, case, session["box"]))
        ledger_scan.verified(db)
        if row["state"] == "suspended":
            _transition(vm, db, case, "confirmed")


def configure_reviewer(vm, public_key):
    """Trusted startup only. Never accept the pin through a case action."""
    from .microvm import MicroVM
    from .sleep import DurableVM
    need(type(vm) in (MicroVM, DurableVM) and not vm.shutdown.is_set(), 409, "PROFILE")
    need(type(public_key) is bytes and len(public_key) == 32, 400, "REVIEW_KEY")
    with vm.guard:
        need(not hasattr(vm, "_appeal_pin"), 409, "REVIEW_PINNED")
        vm._appeal_pin = (Ed25519PublicKey.from_public_bytes(public_key),
                          hashlib.sha256(public_key).hexdigest(), uid())


def _decision(vm, row, nonce, issued):
    pin = getattr(vm, "_appeal_pin", None)
    need(pin, 403, "REVIEW_DISABLED")
    key, fingerprint, instance = pin
    body = dict(action="vander.incident.reinstate.v1", case=dict(row),
                reviewer=fingerprint, instance=instance, nonce=nonce,
                issued=issued, expires=issued+APPEAL_SECONDS)
    return key, fingerprint, json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def appeal_request(vm, token, case):
    """Issue fresh bytes for independent review, superseding any pending request."""
    _authorize(vm, token)
    with vm.tx() as db:
        row = _case(db, case)
        need(row["state"] == "confirmed", 409, "INCIDENT_STATE")
        nonce, issued = uid(), int(vm.clock())
        _, _, decision = _decision(vm, row, nonce, issued)
        result = db.execute("""INSERT INTO incident_appeals VALUES(?,?,?,?,NULL)
            ON CONFLICT(incident) DO UPDATE SET nonce=excluded.nonce, issued=excluded.issued,
            decision=excluded.decision WHERE signature IS NULL""", (case, nonce, issued, decision))
        need(result.rowcount == 1, 409, "APPEAL_USED")
        return decision


def reinstate(vm, token, case, signature=None):
    """Consume one independent approval atomically with the owner's transition."""
    reconcile(vm, token, case)
    with vm.tx() as db:
        row = _case(db, case)
        need(row["state"] == "confirmed", 409, "INCIDENT_STATE")
        req = db.execute("SELECT * FROM incident_appeals WHERE incident=?", (case,)).fetchone()
        need(req and req["signature"] is None and type(signature) is bytes and len(signature) == 64,
             403, "APPEAL_REQUIRED")
        key, fingerprint, decision = _decision(vm, row, req["nonce"], req["issued"])
        need(decision == req["decision"], 403, "APPEAL_CHANGED")
        try:
            key.verify(signature, decision)
        except InvalidSignature as exc:
            raise Problem(403, "APPEAL_INVALID") from exc
        ledger_scan.verified(db)
        need(req["issued"] <= vm.clock() < req["issued"]+APPEAL_SECONDS, 403, "APPEAL_EXPIRED")
        db.execute("UPDATE incident_appeals SET signature=? WHERE incident=?", (signature, case))
        vm.audit(db, "reviewer/"+fingerprint, "incident-approved", case)
        _transition(vm, db, case, "reinstated")


def inspect(vm, token, case):
    _authorize(vm, token)
    with vm.tx() as db:
        return dict(_case(db, case),
                    sessions=[dict(r) for r in db.execute(
                        "SELECT * FROM incident_sessions WHERE incident=? ORDER BY box", (case,))],
                    history=[dict(r) for r in db.execute("""SELECT happened,actor,action FROM audit
                        WHERE resource=? AND action LIKE 'incident-%' ORDER BY rowid""", (case,))])
