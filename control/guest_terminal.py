"""Single outstanding interactive operation, owned by the guest's existing worker."""
import json
import time

from . import incidents, jobs
from .store import day, need


def drive(vm, dbid, channel, job, lease, seconds, deadline, record):
    # A lost response fences the entire VM. Never repeat an input on a new lease.
    stop_at = time.monotonic() + seconds
    oid = job["id"]
    opened = False
    sample_at = 0
    while True:
        with vm.tx() as db:
            now = int(vm.clock())
            box = db.execute("SELECT * FROM boxes WHERE id=?", (dbid,)).fetchone()
            current = jobs.active(db, dbid)
            need(current and current["id"] == oid and current["lease"] == lease
                 and current["state"] in ("launched", "stopping"), 409, "FENCED")
            owner = db.execute("""SELECT 1 FROM vm_sessions v JOIN credentials c ON v.owner=c.id
                WHERE v.box=? AND c.revoked=0 AND c.expires>?""", (dbid, now)).fetchone()
            if (not owner or vm.shutdown.is_set() or time.monotonic() >= deadline
                    or box["expires"] <= now or day(now) != box["hold_day"]
                    or incidents.blocked(db, box["task"])):
                # Re-enter the normal stop path, which accounts for fencing and teardown.
                db.execute("UPDATE jobs SET state='stopping',reason='STOPPED' WHERE id=?", (oid,))
                return
            cancelled = current["state"] == "stopping" or not jobs.valid(db, current, now)
            expired = time.monotonic() >= stop_at
            data = None
            if expired or cancelled:
                if opened:
                    data = {"input": "quit"}
            elif not opened:
                data = {"open": True}
            else:
                row = db.execute("SELECT events, consumed FROM terminal_inputs WHERE id=?", (oid,)).fetchone()
                need(row, 409, "TERMINAL_CLOSED")
                queue = json.loads(row["events"])
                if row["consumed"] < len(queue):
                    data = queue[row["consumed"]]
                    db.execute("UPDATE terminal_inputs SET consumed=consumed+1 WHERE id=?", (oid,))
            # Serialize credential checks with each bounded delivery, never the wait for user input.
            if data is not None or time.monotonic() >= sample_at:
                action = "tty" if data is not None else "sample"
                reply = channel.call(action, data, timeout=2)
                record(vm, db, dbid, action, reply)
                sample_at = time.monotonic()+.5
                if data is not None:
                    result = reply["result"]
                    expected = ("tty ready\n" if "open" in data else
                                f"size {data['rows']}x{data['cols']}\n" if "rows" in data else
                                {"sum": "21\n", "count": "3\n", "quit": "bye\n"}[data["input"]])
                    need(result == expected, 503, "BAD_TERMINAL_REPLY")
                    opened = True
                    if not cancelled and not expired:
                        jobs.append(db, oid, "stdout", result)
            if cancelled:
                jobs.fail(vm, db, current, current["reason"] or "STOPPED")
                return
            if expired or data == {"input": "quit"}:
                jobs.append(db, oid, "timeout" if expired else "exit", "", 124 if expired else 0)
                db.execute("UPDATE jobs SET state='succeeded' WHERE id=?", (oid,))
                return
        time.sleep(.04)
