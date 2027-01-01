"""Bounded execution grants in the dedicated SQLite control profile."""
from contextlib import contextmanager
import re

from . import jobs
from .service import Service, operation
from .store import day, need, uid


class RenewableService(Service):
    profile_prefix = 'renewable-v1/'
    renewable_grants = True
    window = 30

    def __init__(self, path, *args, **kwargs):
        need(not str(path).startswith(('postgres:', 'postgresql:')), 400, 'BACKEND')
        super().__init__(path, *args, **kwargs)

    @contextmanager
    def transaction(self, init):
        with super().transaction(init) as db:
            need(self.mode in ('simulation', 'linux-dev') and not self.auto_wake, 400, 'BACKEND')
            if init:
                db.execute("""CREATE TABLE IF NOT EXISTS active_grants(
                    box text PRIMARY KEY REFERENCES boxes, revision integer NOT NULL,
                    actor text NOT NULL REFERENCES credentials, issued bigint NOT NULL,
                    deadline bigint NOT NULL CHECK(deadline>issued))""")
            yield db

    def _active(self, db, b):
        row = db.execute('SELECT * FROM active_grants WHERE box=?', (b['id'],)).fetchone()
        need(row and row['revision'] == b['revision'] and b['hold_day'] == day(row['issued'])
             and self.budget(db, 'box/'+b['id'])['held'] == self.hold, 503, 'GRANT_INVARIANT')
        return row

    def grant_deadline(self, db, b, actor, now):
        row = self._active(db, b)
        need(row['actor'] == actor, 403, 'GRANT_OWNER')
        need(row['issued'] <= now < row['deadline'], 409, 'WINDOW')
        return row['deadline']

    def _publish(self, db, b, actor, kind, deadline=0):
        # The audit ID doubles as delivery identity. Recipients fence by box revision.
        amount = self.hold if deadline else 0
        self.audit(db, actor, f"grant/{kind}/{b['revision']}/{deadline}/{amount}", b['id'])

    def _open(self, db, b, actor, now, kind):
        cred = db.execute("""SELECT expires FROM credentials WHERE id=? AND task=?
            AND revoked=0""", (actor, b['task'])).fetchone()
        need(cred, 401, 'AUTH')
        deadline = min(now+self.window, b['expires'], cred['expires'], (now//86400+1)*86400)
        need(now <= int(self.clock()) < deadline and b['hold_day'] == day(now), 409, 'WINDOW')
        db.execute('INSERT INTO active_grants VALUES(?,?,?,?,?)',
                   (b['id'], b['revision'], actor, now, deadline))
        self._publish(db, b, actor, kind, deadline)

    def stop(self, db, b, terminate, kind='revoke'):
        super().stop(db, b, terminate)
        current = self.getbox(db, b['id'], b['task'])
        # A launched worker retains its hold until the existing stop protocol finishes.
        if current['hold_day'] is None and db.execute(
                'DELETE FROM active_grants WHERE box=?', (b['id'],)).rowcount:
            self._publish(db, current, 'controller', kind)

    def reconcile(self, db, now, task=None):
        query = """SELECT b.* FROM boxes b WHERE b.state='READY'"""
        for b in db.execute(query+' AND b.task=?' if task else query, (task,) if task else ()).fetchall():
            row = self._active(db, b)
            need(now >= row['issued'], 503, 'CLOCK')
            valid = db.execute("""SELECT 1 FROM credentials WHERE id=? AND task=?
                AND revoked=0 AND expires>?""", (row['actor'], b['task'], now)).fetchone()
            if now >= row['deadline'] or not valid:
                self.stop(db, b, b['expires'] <= now, 'expire' if now >= row['deadline'] else 'revoke')
        super().reconcile(db, now, task)

    def renew(self, db, bid, now):
        """Runs immediately after a successful simulated or Linux settlement."""
        row = db.execute('SELECT * FROM active_grants WHERE box=?', (bid,)).fetchone()
        need(row and row['issued'] <= now < row['deadline'], 409, 'WINDOW')
        db.execute('DELETE FROM active_grants WHERE box=?', (bid,))
        super().renew(db, bid, now)
        db.execute("UPDATE boxes SET revision=revision+1 WHERE id=? AND state='READY'", (bid,))
        b = db.execute('SELECT * FROM boxes WHERE id=?', (bid,)).fetchone()
        if b['state'] == 'READY':
            self._open(db, b, row['actor'], now, 'renew')
            need(now <= int(self.clock()) < row['deadline'], 409, 'WINDOW')
        else:
            self._publish(db, b, row['actor'], 'denied')

    def write(self, db, method, path, data, match, task, scopes, now, actor):
        action = re.fullmatch(r'/v1/sandboxes/([a-f0-9]{32})/(renew|commands|pause|fork)', path)
        if task and action:
            need(('stop' if action[2] == 'pause' else 'run') in scopes, 403, 'SCOPE')
            b = self.getbox(db, action[1], task)
            if action[2] in ('renew', 'commands'):
                need(b['state'] == 'READY', 409, 'STATE')
                previous_deadline = self.grant_deadline(db, b, actor, now)
            if action[2] == 'renew':
                need(method == 'POST' and not data)
                need(match == f'"{b["revision"]}"', 412, 'REVISION')
                need(not jobs.active(db, b['id']), 409, 'BUSY')
                self.release(db, b)
                db.execute('DELETE FROM active_grants WHERE box=?', (b['id'],))
                db.execute('UPDATE boxes SET revision=revision+1,touched=? WHERE id=?', (now, b['id']))
                self.reserve(db, self.getbox(db, b['id'], task), day(now))
                self._open(db, self.getbox(db, b['id'], task), actor, now, 'renew')
                need(now <= int(self.clock()) < previous_deadline, 409, 'WINDOW')
                oid = uid()
                db.execute("INSERT INTO operations VALUES(?,?,'renew',NULL)", (oid, b['id']))
                return 202, operation(dict(id=oid, box=b['id']))
        status, result = super().write(db, method, path, data, match, task, scopes, now, actor)
        if task and (path == '/v1/sandboxes' or path.endswith(('/fork', '/resume'))):
            self._open(db, self.getbox(db, result['resource'], task), actor, now, 'issue')
        if not task and path.startswith('/v1/keys/'):
            self.reconcile(db, int(self.clock()))
        return status, result
