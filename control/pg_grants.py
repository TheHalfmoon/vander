"""Dedicated PostgreSQL 18 test-prepaid profile for trusted local Linux workers."""
from contextlib import contextmanager
import re
import time

from . import jobs, migration
from .grants import RenewableService
from .service import Service, operation
from .store import DEN, day, need, uid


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
    profile_prefix = 'pg-prepaid-v2/'
    sweep_page = 128

    def __init__(self, path, owner, cap=1000000, prices=None, *, mode='linux-dev',
                 bootstrap=False, limits=None):
        need(str(path).startswith(('postgresql://','postgres://')) and not bootstrap
             and mode == 'linux-dev', 400, 'BACKEND')
        migration.preflight(path)
        Service.__init__(self, path, owner, cap, prices, clock=self._now, mode=mode,
                         bootstrap=False, limits=limits)
        with self.tx() as db:
            self._check_completion_schema(db)

    @staticmethod
    def _check_completion_schema(db):
        # record_completion uses a positional INSERT. Refuse pilot layouts and
        # mutable evidence before the server can accept or launch any work.
        valid = db.execute("""SELECT 1 FROM pg_class c
            WHERE c.oid=to_regclass('vander_prepaid.completions')
              AND c.relkind='r' AND c.relpersistence='p' AND NOT c.relrowsecurity
              AND NOT c.relhassubclass AND NOT c.relispartition AND NOT c.relhasrules
              AND NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid=c.oid AND NOT tgisinternal)
              AND ARRAY(SELECT a.attname || ':' || format_type(a.atttypid,a.atttypmod)
                  FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0
                  ORDER BY a.attnum) = ARRAY['id:text','lease:text','period:text','cpu:bigint',
                      'wall:bigint','peak:bigint','stored:bigint','code:integer','stopping:boolean']
              AND NOT EXISTS (SELECT FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0
                  AND (NOT a.attnotnull OR a.attisdropped OR a.atthasdef OR a.attidentity<>''))
              AND EXISTS (SELECT FROM pg_constraint WHERE conrelid=c.oid AND contype='p'
                  AND conkey=ARRAY[1]::smallint[] AND NOT condeferrable)
              AND EXISTS (SELECT FROM pg_constraint WHERE conrelid=c.oid AND contype='f'
                  AND conkey=ARRAY[1]::smallint[] AND confrelid='public.jobs'::regclass
                  AND confkey=ARRAY[1]::smallint[] AND convalidated AND conenforced
                  AND confdeltype='a' AND confupdtype='a' AND NOT condeferrable)
              AND has_table_privilege(c.oid,'SELECT') AND has_table_privilege(c.oid,'INSERT')
              AND NOT has_any_column_privilege(c.oid,'UPDATE')
              AND NOT has_table_privilege(c.oid,'DELETE,TRUNCATE,TRIGGER')
              AND NOT has_any_column_privilege('vander_test_funder',c.oid,'SELECT,INSERT,UPDATE')
              AND NOT has_table_privilege('vander_test_funder',c.oid,'DELETE,TRUNCATE,TRIGGER')
              AND has_table_privilege(to_regclass('vander_prepaid.sweep_cursor'),'SELECT')
              AND has_column_privilege(to_regclass('vander_prepaid.sweep_cursor'),'deadline','UPDATE')
              AND has_column_privilege(to_regclass('vander_prepaid.sweep_cursor'),'job','UPDATE')
            """).fetchone()
        need(valid, 503, 'PREPAID_SCHEMA')
        need(db.execute("SELECT 1 FROM vander_prepaid.sweep_cursor WHERE slot=1").fetchone(),
             503, 'PREPAID_SCHEMA')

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
                WHERE id=1 AND backend='pg-prepaid-v2/linux-dev'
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

    def record_completion(self, oid, lease, stats, stored):
        """Commit measured work before attempting the financial transaction."""
        with self.job_tx(oid) as db:
            j = db.execute("SELECT * FROM jobs WHERE id=? AND lease=? AND state IN ('launched','stopping')",
                           (oid,lease)).fetchone()
            now = int(self.clock())
            # A revoked lease cannot authorize more execution. We must still
            # retain completed usage for the command admitted under that lease.
            need(j and now < j['deadline'],409,'FENCED')
            b = db.execute("SELECT * FROM boxes WHERE id=?",(j['box'],)).fetchone()
            grant = db.execute('SELECT * FROM active_grants WHERE box=?',(b['id'],)).fetchone()
            need(grant and grant['actor']==j['actor'] and grant['issued']<=now<grant['deadline']
                 and b['state'] in ('READY','STOPPING') and b['hold_day']==day(now),409,'EXPIRED')
            cpu,wall,peak,code = (stats[k] for k in ('cpu_us','wall_us','peak_kib','exit_code'))
            need(all(type(v) is int and 0<=v<=10**9 for v in (cpu,wall,peak,stored))
                 and wall and peak and type(code) is int and code in (0,65,124),503,'METER')
            need((self.units(cpu,((peak+1023)//1024)*wall)+DEN-1)//DEN<=self.hold,
                 503,'GRANT_EXCEEDED')
            db.execute("INSERT INTO vander_prepaid.completions VALUES(?,?,?,?,?,?,?,?,?)",
                       (oid,lease,b['hold_day'],cpu,wall,peak,stored,code,j['state']=='stopping'))
            db.execute("UPDATE jobs SET state='quarantine',reason='SETTLEMENT_PENDING' WHERE id=?",(oid,))
            self.audit(db,'worker','measurement-recorded',oid)

    def post_completion(self, oid):
        """Single transaction per recorded job. Late recovery never renews authority."""
        with self.job_tx(oid) as db:
            j = db.execute("SELECT * FROM jobs WHERE id=?",(oid,)).fetchone()
            if j['state']=='succeeded':
                return False
            need(j['state']=='quarantine' and j['reason']=='SETTLEMENT_PENDING',409,'FENCED')
            row = db.execute("SELECT * FROM vander_prepaid.completions WHERE id=? AND lease=?",
                             (oid,j['lease'])).fetchone()
            b = db.execute("SELECT * FROM boxes WHERE id=?",(j['box'],)).fetchone()
            need(row and row['period']==b['hold_day'] and
                 self.budget(db,'box/'+b['id'])['held']==self.hold,409,'SETTLEMENT')
            now = int(self.clock())
            grant = db.execute('SELECT * FROM active_grants WHERE box=?',(b['id'],)).fetchone()
            need(grant and grant['actor']==j['actor'],409,'SETTLEMENT')
            db.execute("INSERT INTO samples VALUES(?,?,?,?,?,?)",
                       (oid,row['cpu'],row['wall'],row['peak'],row['stored'],row['code']))
            self.settle(db,b,oid,row['period'],row['cpu'],((row['peak']+1023)//1024)*row['wall'],'linux-dev')
            db.execute("UPDATE jobs SET state='succeeded',reason=NULL WHERE id=?",(oid,))
            jobs.append(db,oid,'timeout' if row['code']==124 else 'exit','',row['code'])
            if (not row['stopping'] and b['state']=='READY' and grant['issued']<=now<grant['deadline']
                    and day(now)==row['period'] and jobs.valid(db,j,now)):
                self.renew(db,b['id'],now)
                db.execute("UPDATE boxes SET touched=? WHERE id=?",(now,b['id']))
                need(jobs.valid(db,j,int(self.clock())),409,'FENCED')
            else:
                fresh = db.execute("SELECT * FROM boxes WHERE id=?",(b['id'],)).fetchone()
                self.stop(db,fresh,b['state']=='STOPPING' or b['expires']<=now,'recovered')
            self.audit(db,'worker','settle',oid)
            return True

    def _retry_page(self):
        with self.tx() as db:
            cursor = db.execute("""SELECT deadline,job FROM vander_prepaid.sweep_cursor
                                   WHERE slot=1 FOR UPDATE""").fetchone()
            need(cursor, 503, 'PREPAID_SCHEMA')
            pending = db.execute("""SELECT id,deadline FROM jobs WHERE state='quarantine'
                AND reason='SETTLEMENT_PENDING'
                ORDER BY (deadline,id)<=(?,?),deadline,id LIMIT ?""",
                (cursor['deadline'],cursor['job'],self.sweep_page)).fetchall()
            if pending:
                last = pending[-1]
                db.execute("UPDATE vander_prepaid.sweep_cursor SET deadline=?,job=? WHERE slot=1",
                           (last['deadline'],last['id']))
            return pending

    def sweep(self):
        failed = False
        try:
            for row in self._retry_page():
                try:
                    self.post_completion(row['id'])
                except Exception:
                    # The job transaction rolled back. Keep its hold and retry later.
                    failed = True
        finally:
            try:
                super().sweep()
            except Exception:
                # A damaged grant can also fail the base READY-box invariant.
                # Retry expiry by task so that unrelated grants still expire.
                with self.tx() as db:
                    tasks = db.execute("SELECT DISTINCT task FROM boxes WHERE state!='TERMINATED'").fetchall()
                    for task in tasks:
                        try:
                            with db.db.transaction():
                                self.reconcile(db, int(self.clock()), task['task'])
                        except Exception:
                            continue
                raise
        # The HTTP health gate must not reopen just because a failed row was
        # outside this page, or because another controller advanced the cursor.
        with self.tx() as db:
            outstanding = db.execute("""SELECT 1 FROM jobs WHERE state='quarantine'
                AND reason='SETTLEMENT_PENDING' LIMIT 1""").fetchone()
        need(not failed and not outstanding, 503, 'SETTLEMENT_PENDING')
