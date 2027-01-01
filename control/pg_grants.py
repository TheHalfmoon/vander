"""Dedicated PostgreSQL 18 test-prepaid profile for trusted local Linux workers."""
from contextlib import contextmanager
import re
import time

from . import jobs, migration
from .grants import RenewableService
from .service import Service, operation
from .store import need, uid


def install(admin):
    """Offline enrollment on a virgin expanded linux-dev cell, after roles.sql."""
    import psycopg
    with psycopg.connect(admin, connect_timeout=5) as db:
        db.execute("SET LOCAL search_path=pg_catalog,public,pg_temp")
        db.execute("SET LOCAL lock_timeout='5s'")
        db.execute("SELECT pg_advisory_xact_lock(80731429)")
        migration.check(db, migration.EXPANDED)
        need(db.execute("""SELECT FROM profile WHERE id=1 AND backend='linux-dev'
                AND to_regnamespace('dispatch') IS NULL
                AND to_regnamespace('vander_identity') IS NULL
                AND NOT EXISTS (SELECT FROM boxes)
                AND NOT EXISTS (SELECT FROM budgets WHERE held<>0 OR spent<>0)
                AND NOT EXISTS (SELECT FROM credentials)""").fetchone() is not None,
             409, 'FRESH_DB_REQUIRED')
        db.execute((migration.SQL/'005_grants.sql').read_text('utf8'))
        migration.check(db, migration.EXPANDED)


def fund(dsn, org, amount, reference):
    """Import one controlled prepaid receipt using a separate test-funder login."""
    import psycopg
    need(type(amount) is int and 1 <= amount <= 10**12)
    need(isinstance(org, str) and re.fullmatch('[a-z0-9-]{1,48}', org))
    need(isinstance(reference, str) and re.fullmatch('[a-z0-9_-]{1,96}', reference))
    wallet = 'wallet/' + org
    with psycopg.connect(dsn, connect_timeout=5) as db:
        db.execute("SET LOCAL lock_timeout='5s'")
        db.execute("SELECT pg_advisory_xact_lock_shared(80731429)")
        db.execute("SELECT pg_advisory_xact_lock(302,hashtext(%s))", (org,))
        changed = db.execute("""INSERT INTO vander_prepaid.funding(reference,wallet,amount)
            VALUES(%s,%s,%s) ON CONFLICT DO NOTHING""", (reference,wallet,amount)).rowcount
        old = db.execute("""SELECT wallet,amount FROM vander_prepaid.funding
            WHERE reference=%s""", (reference,)).fetchone()
        need(old == (wallet,amount), 409, 'FUNDING_CONFLICT')
        return bool(changed)


class PgRenewableService(RenewableService):
    """Use the regular tenant API, job queue, leases, journal, sweeper and outbox."""
    profile_prefix = 'pg-prepaid-v1/'

    def __init__(self, path, owner, cap=1000000, prices=None, *, mode='linux-dev',
                 bootstrap=False, limits=None):
        need(str(path).startswith(('postgresql://','postgres://')) and not bootstrap
             and mode == 'linux-dev', 400, 'BACKEND')
        migration.preflight(path)
        Service.__init__(self, path, owner, cap, prices, clock=self._now, mode=mode,
                         bootstrap=False, limits=limits)

    def _now(self):
        # Use PG time across controllers, including after waiting for advisory locks.
        db = getattr(self.parallel, 'clock_db', None)
        if db is None:
            return time.time()  # Non-authoritative scheduling outside transactions.
        return float(db.execute("SELECT extract(epoch FROM clock_timestamp()) t").fetchone()['t'])

    @contextmanager
    def transaction(self, init):
        need(not init and not self.auto_wake, 400, 'BACKEND')
        with Service.transaction(self, False) as db:
            db.execute("SET LOCAL search_path=pg_catalog,vander_prepaid,public,pg_temp")
            valid = db.execute("""SELECT 1 FROM public.profile
                WHERE id=1 AND backend='pg-prepaid-v1/linux-dev'
                AND pg_has_role(session_user,'vander_service','MEMBER')
                AND NOT pg_has_role(session_user,'vander_test_funder','MEMBER')
                AND current_setting('transaction_isolation')='read committed'
                AND to_regnamespace('dispatch') IS NULL
                AND to_regnamespace('vander_identity') IS NULL
                AND to_regclass('active_grants')='vander_prepaid.active_grants'::regclass
                AND NOT has_table_privilege('vander_prepaid.funding','INSERT')
                AND NOT has_any_column_privilege('vander_prepaid.funding','INSERT')
                AND NOT has_any_column_privilege('vander_prepaid.funding','UPDATE')
                AND NOT has_table_privilege('vander_prepaid.funding','DELETE,TRUNCATE')""").fetchone()
            need(valid, 403, 'PROFILE')
            self.parallel.clock_db = db
            try:
                yield db
            finally:
                self.parallel.clock_db = None

    def reserve(self, db, box, period):
        # Store.adjust takes the same organization lock before locking all the
        # budget rows in canonical order. A refused renewal rolls back to the
        # service savepoint without rolling back the preceding settlement.
        org = db.execute('SELECT org FROM tasks WHERE id=?', (box['task'],)).fetchone()['org']
        db.execute('SELECT pg_advisory_xact_lock(302,hashtext(?))', (org,))
        wallet = 'wallet/' + org
        funded = db.execute("""SELECT coalesce(sum(amount),0) total
            FROM vander_prepaid.funding WHERE wallet=?""", (wallet,)).fetchone()['total']
        budget = self.budget(db,wallet)
        need(budget['spent'] + budget['held'] + self.hold <= funded, 422, 'PREPAID')
        super().reserve(db,box,period)

    def write(self, db, method, path, data, match, task, scopes, now, actor):
        # Rotate the grant while a command is running without ever lengthening
        # the command lease or moving an unsettled hold into a different day.
        renewal = re.fullmatch(r'/v1/sandboxes/([a-f0-9]{32})/renew', path)
        if task and renewal:
            need(method == 'POST' and not data)
            need('run' in scopes, 403, 'SCOPE')
            b = self.getbox(db, renewal[1], task)
            job = jobs.active(db,b['id'])
            if job:
                need(b['state']=='READY' and job['state'] in ('queued','running','launched'),
                     409, 'BUSY')
                deadline = self.grant_deadline(db,b,actor,now)
                need(job['actor']==actor and now < job['deadline'], 409, 'FENCED')
                need(match == f'"{b["revision"]}"', 412, 'REVISION')
                db.execute('DELETE FROM active_grants WHERE box=?', (b['id'],))
                db.execute('UPDATE boxes SET revision=revision+1,touched=? WHERE id=?',
                           (now,b['id']))
                self._open(db,self.getbox(db,b['id'],task),actor,now,'renew')
                need(now <= int(self.clock()) < min(deadline,job['deadline']), 409, 'WINDOW')
                oid = uid()
                db.execute("INSERT INTO operations VALUES(?,?,'renew',NULL)", (oid,b['id']))
                return 202,operation(dict(id=oid,box=b['id']))
        return super().write(db,method,path,data,match,task,scopes,now,actor)
