"""Local operator workflow for the single-writer Firecracker development service."""
import hmac
from . import jobs
from .store import DEN, need, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, target TEXT NOT NULL, reason TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('reported','suspended','confirmed','reinstated')));
CREATE INDEX IF NOT EXISTS incident_scope ON incidents(state,kind,target);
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
    need(type(vm) is MicroVM and not vm.shutdown.is_set(), 409, "PROFILE")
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


def suspend(vm, token, case):
    """Snapshot every nonterminal session atomically with admission denial."""
    _authorize(vm, token)
    with vm.tx() as db:
        row = _case(db, case)
        if row["state"] in ("suspended", "confirmed"):
            return
        need(row["state"] == "reported", 409, "INCIDENT_STATE")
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


def _balances(vm, db):
    # Dedicated development ledger. Other live sessions may still hold funds.
    totals = {}
    for row in db.execute("""SELECT m.*,b.task,t.org,t.project,t.agent FROM movements m
                             JOIN boxes b ON b.id=m.box JOIN tasks t ON t.id=b.task"""):
        period = "period/" + row["org"] + "/"
        for key in ("box/"+row["box"], "task/"+row["task"], "project/"+row["project"],
                    "agent/"+row["agent"], "org/"+row["org"], "wallet/"+row["org"],
                    period+row["day"], period+row["day"][:7]):
            held, spent = totals.get(key, (0, 0))
            totals[key] = held + row["delta_hold"], spent + row["delta_spent"]
    for row in db.execute("SELECT id,held,spent FROM budgets"):
        need(totals.pop(row["id"], (0, 0)) == (row["held"], row["spent"]),
             409, "ACCOUNTING_MISMATCH")
    need(not totals, 409, "ACCOUNTING_MISMATCH")


def confirm(vm, token, case):
    """Retry after sweep if pending. Never release funds or infer a stop from elapsed time."""
    _authorize(vm, token)
    with vm.tx() as db:
        row = _case(db, case)
        need(row["state"] in ("suspended", "confirmed"), 409, "INCIDENT_STATE")
        for session in db.execute("SELECT * FROM incident_sessions WHERE incident=?", (case,)).fetchall():
            scope, proof, gross = _verify(vm, db, session)
            db.execute("""UPDATE incident_sessions SET scope=?,proof=?,gross_u=?
                WHERE incident=? AND box=?""", (scope, proof, gross, case, session["box"]))
        _balances(vm, db)
        if row["state"] == "suspended":
            _transition(vm, db, case, "confirmed")


def reinstate(vm, token, case):
    """Uphold an appeal. Independent cases and prior credential revocations still apply."""
    _authorize(vm, token)
    with vm.tx() as db:
        state = _case(db, case)["state"]
        if state == "reinstated":
            return
        need(state == "confirmed", 409, "INCIDENT_STATE")
        _transition(vm, db, case, "reinstated")


def inspect(vm, token, case):
    _authorize(vm, token)
    with vm.tx() as db:
        return dict(_case(db, case),
                    sessions=[dict(r) for r in db.execute(
                        "SELECT * FROM incident_sessions WHERE incident=? ORDER BY box", (case,))],
                    history=[dict(r) for r in db.execute("""SELECT happened,actor,action FROM audit
                        WHERE resource=? AND action LIKE 'incident-%' ORDER BY rowid""", (case,))])
