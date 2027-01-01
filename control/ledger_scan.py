"""Resumable reconciliation for the private SQLite cell.

Each step runs inside one caller-owned BEGIN IMMEDIATE. Source mutations
invalidate progress and completed results in the same transaction as the
mutation. An interrupted step either commits both totals and cursor or neither.
"""
from .store import need

BATCH = 256


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS ledger_scan(
        slot INTEGER PRIMARY KEY CHECK(slot=1),
        phase TEXT NOT NULL CHECK(phase IN ('clear','moves','budgets','done')),
        last_key TEXT, last_seq INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS ledger_totals(
        id TEXT NOT NULL PRIMARY KEY,
        held INTEGER NOT NULL CHECK(typeof(held)='integer'),
        spent INTEGER NOT NULL CHECK(typeof(spent)='integer'))""")
    db.execute("INSERT OR IGNORE INTO ledger_scan VALUES(1,'clear',NULL,NULL)")
    for table in ("movements", "budgets", "boxes", "tasks"):
        for action in ("INSERT", "UPDATE", "DELETE"):
            # An idle heartbeat does not change a movement's attribution.
            operation = "UPDATE OF id,task" if (table, action) == ("boxes", "UPDATE") else action
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS invalidate_{table}_{action}
                AFTER {operation} ON {table} BEGIN
                UPDATE ledger_scan SET phase='clear',last_key=NULL,last_seq=NULL
                    WHERE slot=1 AND phase!='clear';
                END""")


def verified(db):
    """Check inside the transaction authorizing the consequential decision."""
    need(db.execute("SELECT 1 FROM ledger_scan WHERE slot=1 AND phase='done'").fetchone(),
         409, "RECONCILIATION_PENDING")


def _matches(ok):
    need(ok, 409, "ACCOUNTING_MISMATCH")


def _moves(db, key, seq):
    # The composite primary key survives VACUUM and database backup/restore.
    clause = "" if key is None else "WHERE (m.box,m.seq) > (?,?)"
    params = () if key is None else (key, seq)
    rows = db.execute(f"""SELECT m.box,m.seq,m.day,m.delta_hold,m.delta_spent,
                         b.task,t.org,t.project,t.agent FROM movements m
                         LEFT JOIN boxes b ON b.id=m.box LEFT JOIN tasks t ON t.id=b.task
                         {clause} ORDER BY m.box,m.seq LIMIT ?""", (*params, BATCH)).fetchall()
    changes = {}
    for box, number, day, held, spent, task, org, project, agent in rows:
        _matches(all(type(x) is str for x in (box, day, task, org, project, agent))
                 and all(type(x) is int for x in (number, held, spent)))
        period = "period/" + org + "/"
        for account in ("box/"+box, "task/"+task, "project/"+project, "agent/"+agent,
                        "org/"+org, "wallet/"+org, period+day, period+day[:7]):
            previous, paid = changes.get(account, (0, 0))
            changes[account] = previous + held, paid + spent
    db.executemany("""INSERT INTO ledger_totals VALUES(?,?,?)
        ON CONFLICT(id) DO UPDATE SET held=held+excluded.held,spent=spent+excluded.spent""",
        ((account, *amounts) for account, amounts in changes.items()))
    if len(rows) < BATCH:
        return "budgets", None, None
    return "moves", rows[-1][0], rows[-1][1]


def _budgets(db, key):
    clause = "" if key is None else "WHERE b.id > ?"
    params = () if key is None else (key,)
    rows = db.execute(f"""SELECT b.id,b.held,b.spent,coalesce(t.held,0),coalesce(t.spent,0)
                         FROM budgets b LEFT JOIN ledger_totals t ON t.id=b.id
                         {clause} ORDER BY b.id LIMIT ?""", (*params, BATCH)).fetchall()
    for account, held, spent, expected, paid in rows:
        _matches(type(account) is str and (held, spent) == (expected, paid))
    db.executemany("DELETE FROM ledger_totals WHERE id=?", ((row[0],) for row in rows))
    if len(rows) < BATCH:
        # Even a net-zero account with postings must have a budget.
        _matches(not db.execute("SELECT 1 FROM ledger_totals LIMIT 1").fetchone())
        return "done", None, None
    return "budgets", rows[-1][0], None


def advance(db):
    need(db.in_transaction, 409, "RECONCILIATION_TRANSACTION")
    phase, key, seq = db.execute("SELECT phase,last_key,last_seq FROM ledger_scan WHERE slot=1").fetchone()
    if phase == "done":
        return True
    if phase == "clear":
        removed = db.execute("""DELETE FROM ledger_totals WHERE rowid IN
                                (SELECT rowid FROM ledger_totals LIMIT ?)""", (BATCH,)).rowcount
        if removed == BATCH:
            return False
        state = ("moves", None, None)
    elif phase == "moves":
        state = _moves(db, key, seq)
    else:
        _matches(phase == "budgets")
        state = _budgets(db, key)
    db.execute("UPDATE ledger_scan SET phase=?,last_key=?,last_seq=? WHERE slot=1", state)
    return state[0] == "done"
