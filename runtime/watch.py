"""Single-grant cgroup observer. Run separately from the controller and worker."""
import os
from pathlib import Path
import time

from .guardian import exchange
from .meter import Window
from .trial import measure


def observe(database, key, cancelled):
    """The guardian must already hold the execution stopped until the meter arms."""
    issued = time.monotonic_ns()
    reservation = exchange("meter-challenge", key, issued_ns=issued)
    pid = reservation["pid"]
    if type(pid) is not int or pid <= 1 or Path(key.identity).name != key.identity or key.identity in ("", ".."):
        raise ValueError("untrusted execution")
    scope = Path("/sys/fs/cgroup/vander") / key.identity

    def stop():
        evidence = exchange("fence", key, pid=pid)
        return evidence["fenced"] is True and evidence["owners"] == []

    window = Window(database, stop)
    try:
        # An open directory pins the scope across rename and prevents path reuse.
        fd = os.open(scope, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        try:
            if os.fstat(fd).st_ino != reservation["scope_inode"]:
                raise PermissionError("scope mismatch")
            pinned = Path("/proc/self/fd") / str(fd)
            window.arm(key.identity, key.boot, key.epoch, 1, issued, measure(pinned, pid))
            exchange("meter-armed", key, issued_ns=issued, expires_ns=window.deadline,
                     ticket=reservation["ticket"])
            while not cancelled.wait(.2):
                event = window.tick(lambda: measure(pinned, pid))
                if event is None:
                    break
                exchange("usage", key, sample=event)
        finally:
            os.close(fd)
    finally:
        window.close()


def replay(database, key):
    """Idempotency key is the execution, epoch, grant sequence and sample number."""
    import sqlite3
    db = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        cursor = db.execute("""SELECT s.* FROM samples s JOIN grants g USING(box,epoch,seq)
            WHERE box=? AND epoch=? AND g.boot=? AND g.state='stopped' ORDER BY seq,n""",
                            (key.identity, key.epoch, key.boot))
        for event in cursor:
            exchange("usage", key, sample=event)
    finally:
        db.close()
