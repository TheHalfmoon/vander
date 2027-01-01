"""Single-owner takeover of a trusted guest panel, with a dedicated test wallet."""
from contextlib import contextmanager
import hashlib
import json
import re
import secrets
import time

from .session import Session


PROJECT = "test-1"


def _owner(owner):
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", owner):
        raise PermissionError("owner credential required")
    return hashlib.sha256(owner.encode("ascii")).digest()


def enroll(sim, owner):
    """Trusted provisioning, once per disposable simulator after consent and verification."""
    with sim._transaction() as db:
        wallet = sim.replay(db, PROJECT)
        if not wallet.verified or not wallet.consent or wallet.held:
            raise PermissionError("eligible test wallet required")
        db.execute("""CREATE TABLE desktop_state(slot INTEGER PRIMARY KEY CHECK(slot=1),
            owner BLOB NOT NULL, generation INTEGER NOT NULL, version TEXT NOT NULL,
            disabled INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE desktop_audit(seq INTEGER PRIMARY KEY, generation INTEGER NOT NULL,
            epoch INTEGER NOT NULL, at_ns INTEGER NOT NULL, action TEXT NOT NULL,
            scopes TEXT NOT NULL, units INTEGER NOT NULL, event INTEGER UNIQUE, bytes INTEGER NOT NULL)""")
        db.execute("INSERT INTO desktop_state VALUES(1,?,0,'v1',0)", (_owner(owner),))


class _Audit(list):
    def __init__(self, gate):
        self.gate = gate

    def append(self, entry):
        gate = self.gate
        try:
            with gate.sim._transaction() as db:
                gate.write(db, entry[2], scopes=entry[3] if len(entry) == 4 else ())
                if entry[2] == "record-denied":
                    db.execute("UPDATE desktop_state SET disabled=1")
        except BaseException:
            gate.closed = True
            gate._clear()
            raise
        super().append(entry)


class _Gate(Session):
    def __init__(self, sim, owner, page):
        super().__init__("lab", "owner")
        self.sim, self.page = sim, page
        with sim._transaction() as db:
            fingerprint, generation, version, disabled = db.execute(
                "SELECT owner,generation,version,disabled FROM desktop_state WHERE slot=1").fetchone()
            if not secrets.compare_digest(fingerprint, _owner(owner)):
                raise PermissionError("owner mismatch")
            self.generation = generation + 1
            self.record_disabled = bool(disabled)
            self.acceptance = sim.replay(db, PROJECT).acceptance
            if not self.acceptance:
                raise PermissionError("wallet consent required")
            db.execute("UPDATE desktop_state SET generation=?", (self.generation,))
            self.write(db, "recover-revoked" if generation else "start")
        # Rehydrate the last committed synthetic value on a fresh display.
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,20}", version):
            raise PermissionError("invalid panel state")
        if page.send(b"SET " + version.encode("ascii")) != b"OK":
            raise PermissionError("state restore failed")
        page.version = version
        self.audit = _Audit(self)

    def write(self, db, action, *, scopes=(), units=0, event=None, size=0):
        if db.execute("SELECT generation FROM desktop_state").fetchone() != (self.generation,):
            raise PermissionError("superseded")
        db.execute("""INSERT INTO desktop_audit(generation,epoch,at_ns,action,scopes,units,event,bytes)
                   VALUES(?,?,?,?,?,?,?,?)""", (self.generation, self.epoch, time.time_ns(), action,
                                                json.dumps(scopes), units, event, size))

    def invite(self, tenant, actor, viewer, *, scopes=(), seconds=60):
        if viewer != "viewer" or not set(scopes) <= {"input"}:
            raise PermissionError("takeover only")
        return super().invite(tenant, actor, viewer, scopes=scopes, seconds=seconds)

    def _charge(self, units, *, apply=None, size=0):
        changed = False
        try:
            with self.sim._transaction() as db:
                # Reserve two adjacent event numbers in a dedicated local range.
                count = db.execute("SELECT coalesce(max(event),500000000000) FROM desktop_audit").fetchone()[0]
                job, finish, at = count+1, count+2, int(time.time())
                if finish >= 900000000000 or db.execute(
                        "SELECT 1 FROM events WHERE project=? AND event IN (?,?)", (PROJECT, job, finish)).fetchone():
                    raise PermissionError("test event collision")
                for number, action, ref in ((job, "reserve", 0), (finish, "finish", job)):
                    receipt = self.sim._post(PROJECT, number, action, at, units, ref, None, transaction=db)
                    if receipt["status"] != "ok":
                        raise PermissionError("test payment declined")
                if receipt["wallet"]["acceptance"] != self.acceptance or self.clock() >= self.until:
                    raise PermissionError("expired takeover")
                if apply:
                    changed = True
                    apply()
                    db.execute("UPDATE desktop_state SET version=?", (self.page.version,))
                self.write(db, "edit" if apply else "frame", units=units, event=finish, size=size)
        except BaseException:
            if changed or apply is None:
                self.closed = True
                self._clear()
            if changed:
                # The guest may have changed before a failed commit. Refuse
                # further access until a replacement restores the journal.
                try:
                    with self.sim._transaction() as db:
                        self.write(db,"edit-uncertain")
                except Exception:
                    # Preserve the original display error when audit storage is unavailable.
                    pass
            raise

    def input(self, tenant, viewer, handle, action):
        return super().input(tenant, viewer, handle, lambda: self._charge(3, apply=action))

    def frame(self, tenant, viewer, handle, capture_png, *, screenshot=False):
        with self.lock:
            self._check(tenant, viewer, handle, "view")
            with self.sim._transaction() as db:
                wallet = self.sim.replay(db,PROJECT)
                if not wallet.consent or not wallet.verified or wallet.acceptance != self.acceptance:
                    raise PermissionError("withdrawn wallet")
        data = super().frame(tenant, viewer, handle, capture_png, screenshot=screenshot)
        with self.lock:
            self._check(tenant, viewer, handle, "view")
            self._charge(1, size=len(data))
            return data

    def report(self, tenant, actor):
        with self.lock:
            result = super().report(tenant, actor)
            with self.sim._transaction() as db:
                wallet = self.sim.replay(db, PROJECT).snapshot()
                recent = db.execute("""SELECT seq,generation,epoch,at_ns,action,scopes,units,event,bytes
                    FROM desktop_audit ORDER BY seq DESC LIMIT 20""").fetchall()
                spend = db.execute("SELECT sum(units) FROM desktop_audit").fetchone()[0]
            return dict(result, generation=self.generation, history=recent[::-1],
                        desktop_u=spend, available_u=wallet["available"])


@contextmanager
def takeover(sim, owner, page):
    import fcntl
    with sim.path.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        gate = _Gate(sim, owner, page)
        try:
            with gate.watch_expiry():
                yield gate
        finally:
            if not gate.closed:
                gate.revoke("lab", "owner", close=True)


def supervise(sim, owner, page, ready, stop):
    """Serve one fresh, parent-owned Firecracker panel on loopback."""
    from .guest import GuestHandler, HTTPServer
    with takeover(sim, owner, page) as gate, HTTPServer(("127.0.0.1", 0), GuestHandler) as server:
        server.owner, server.gate, server.page = owner, gate, page
        server.desktop, server.failed = True, False
        server.address = "127.0.0.1:" + str(server.server_port)
        server.remaining, server.timeout, server.deadline = 512, .1, time.monotonic()+40
        ready("http://" + server.address)
        while (not server.failed and not gate.closed and not stop.is_set()
               and server.remaining > 0 and time.monotonic() < server.deadline):
            server.handle_request()
