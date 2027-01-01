"""Bounded input for the built-in, trusted SQLite Linux worker and ordinary Firecracker development VM."""
import json
import os
import sqlite3
import sys

from . import jobs
from .store import need


def supported(s, db):
    return ((s.mode == "linux-dev" or getattr(s, "guest_tty", False)) and isinstance(db, sqlite3.Connection)
            and not getattr(s, "external_workers", False) and not hasattr(s, "dispatcher")
            and not s.profile_prefix and sys.platform == "linux" and os.geteuid() != 0)


def _supported(s, db):
    need(supported(s, db), 422, "TERMINAL_UNAVAILABLE")


def open_session(s, db, oid, argv):
    if argv != ["pty-demo", "live"]:
        return
    _supported(s, db)
    row = db.execute("""SELECT c.scopes FROM credentials c JOIN jobs j ON j.actor=c.id
                        WHERE j.id=?""", (oid,)).fetchone()
    need(row and {"read", "run", "files"} <= set(row["scopes"].split()), 403, "SCOPE")
    install(db)
    db.execute("UPDATE operations SET action='terminal' WHERE id=?", (oid,))
    db.execute("INSERT INTO terminal_inputs VALUES(?, '[]', 0)", (oid,))


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS terminal_inputs(
        id TEXT PRIMARY KEY REFERENCES jobs ON DELETE CASCADE,
        events TEXT NOT NULL, consumed INTEGER NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS terminal_close AFTER UPDATE OF state ON jobs
        WHEN NEW.state NOT IN ('queued','running','launched')
        BEGIN DELETE FROM terminal_inputs WHERE id=NEW.id; END""")


def send(s, db, oid, data, task, scopes, actor):
    _supported(s, db)
    need({"read", "run", "files"} <= set(scopes), 403, "SCOPE")
    job = db.execute("""SELECT j.* FROM jobs j JOIN operations o ON j.id=o.id
        JOIN boxes b ON j.box=b.id WHERE j.id=? AND o.action='terminal' AND b.task=?""",
        (oid, task)).fetchone()
    need(job, 404, "NOT_FOUND")
    need(job["actor"] == actor, 403, "SCOPE")
    need(job["state"] in ("queued", "running", "launched")
         and jobs.valid(db, job, int(s.clock())), 409, "TERMINAL_CLOSED")
    row = db.execute("SELECT events FROM terminal_inputs WHERE id=?", (oid,)).fetchone()
    need(row, 409, "TERMINAL_CLOSED")
    events = json.loads(row["events"])
    need(not events or events[-1].get("input") != "quit", 409, "TERMINAL_CLOSED")
    if set(data) == {"input"}:
        need(data["input"] in ("sum", "count", "quit"))
        need(data["input"] == "quit" or sum("input" in e for e in events) < 7,
             422, "INPUT_LIMIT")
    else:
        need(set(data) == {"rows", "cols"} and all(
            type(n) is int and 1 <= n <= 500 for n in data.values()))
        need(sum("rows" in e for e in events) < 16, 422, "INPUT_LIMIT")
    events.append(data)
    db.execute("UPDATE terminal_inputs SET events=? WHERE id=?", (json.dumps(events), oid))
    return 200, dict(id=oid, seq=len(events))


def driver(s, oid, lease):
    def pump(deliver):
        # Hold the SQLite writer lock through the one bounded PTY write. A
        # committed revocation or cancellation cannot race delivery. No worker
        # resumes another worker's launched lease after an ambiguous commit.
        with s.job_tx(oid) as db:
            _supported(s, db)
            job = db.execute("""SELECT * FROM jobs WHERE id=? AND lease=?
                AND state='launched'""", (oid, lease)).fetchone()
            need(jobs.valid(db, job, int(s.clock())), 409, "FENCED")
            row = db.execute("SELECT * FROM terminal_inputs WHERE id=?", (oid,)).fetchone()
            need(row, 409, "TERMINAL_CLOSED")
            events = json.loads(row["events"])
            index = row["consumed"]
            if index < len(events):
                deliver(events[index])
                db.execute("UPDATE terminal_inputs SET consumed=consumed+1 WHERE id=?", (oid,))
    return pump
