"""Opt-in disposable PostgreSQL 18 test. No production DSN is accepted."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

from . import jobs, migration
from .pg_grants import PgRenewableService, fund, install
from .store import Problem, uid


@unittest.skipUnless(os.getenv("VANDER_PG_GRANTS")=="18","requires pg_virtualenv -t -v 18")
class Prepaid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        from psycopg import sql
        from engineering.v6.pg_cutover import fixture
        admin, urls = fixture()
        cls.admin_dsn = admin.path
        cls.migrator = urls['migrate6']
        migration.migrate(cls.migrator)
        install(admin.path)
        cls.dsn, cls.owner = urls['client6'], admin.owner
        password = uid()
        with psycopg.connect(admin.path) as db:
            db.execute(sql.SQL("CREATE ROLE fixture_funder LOGIN PASSWORD {}").format(sql.Literal(password)))
            db.execute("GRANT vander_test_funder TO fixture_funder")
        cls.funder = f"postgresql://fixture_funder:{password}@localhost:{os.environ['PGPORT']}/"+admin.path.split('/')[-1]
        cls.service = PgRenewableService(cls.dsn,cls.owner)
        cls.peer = PgRenewableService(cls.dsn,cls.owner)

    def setUp(self):
        self.org = uid()
        self.task = uid()
        self.api = self.service.request
        self.api('POST','/v1/organizations',self.owner,dict(org=self.org,cap_u=1000),uid())
        self.api('POST','/v1/projects',self.owner,dict(org=self.org,project=self.org,cap_u=1000),uid())
        self.actor = self.issue(self.task)

    def issue(self, task):
        self.api('POST','/v1/tasks',self.owner,dict(org=self.org,project=self.org,task=task,
                 agent=task,cap_u=500),uid())
        return self.api('POST','/v1/keys',self.owner,dict(project=self.org,task=task,
                        scopes=['run','stop','files','read'],ttl_s=600),uid())[1]

    def create(self, task=None, actor=None):
        return self.api('POST','/v1/sandboxes',(actor or self.actor)['token'],
                        dict(task=task or self.task,template='python-v1',ttl_s=600,budget_u=300),uid())[1]['resource']

    def start(self, amount=300):
        fund(self.funder,self.org,amount,uid())
        self.box = self.create()
        self.url = '/v1/sandboxes/'+self.box

    def renew(self, key, service=None):
        return (service or self.service).request('POST',self.url+'/renew',self.actor['token'],None,key,'"1"')

    def submit(self):
        return self.api('POST',self.url+'/commands',self.actor['token'],
                        dict(argv=['pwd'],timeout_s=2),uid(),'"1"')[1]['id']

    def check(self, revision, held, entries):
        with self.service.tx() as db:
            self.assertEqual(self.service.getbox(db,self.box,self.task)['revision'],revision)
            grants = db.execute('SELECT * FROM active_grants WHERE box=?',(self.box,)).fetchall()
            self.assertEqual(len(grants),int(bool(held)))
            if grants:
                self.assertEqual(grants[0]['revision'], revision)
            charges = db.execute("""SELECT debit FROM journal WHERE box=? AND reason='linux-dev'""",
                                 (self.box,)).fetchall()
            self.assertEqual(len(charges),entries)
            spent = sum(c['debit'] for c in charges)
            self.assertLessEqual(spent,entries*self.service.hold)
            for key in ('wallet/'+self.org,'org/'+self.org,'project/'+self.org,'agent/'+self.task,
                        'task/'+self.task,'box/'+self.box):
                b = self.service.budget(db,key)
                self.assertEqual((b['held'],b['spent']),(held,spent))
                self.assertLessEqual(held+spent,b['cap'])
            events = db.execute("""SELECT a.id,o.event FROM audit a LEFT JOIN outbox o ON a.id=o.event
                WHERE a.resource=? AND a.action LIKE ?""",(self.box,'grant/%')).fetchall()
            self.assertEqual(len(events),revision)
            self.assertTrue(all(e['id']==e['event'] for e in events))

    def test_funding_role_replay_and_competing_tasks(self):
        import psycopg
        with self.assertRaisesRegex(Problem,'PREPAID'):
            self.create()
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            fund(self.dsn,self.org,140,uid())
        key = uid()
        self.assertTrue(fund(self.funder,self.org,140,key))
        self.assertFalse(fund(self.funder,self.org,140,key))
        with self.assertRaisesRegex(Problem,'FUNDING_CONFLICT'):
            fund(self.funder,self.org,141,key)
        task = uid()
        actor = self.issue(task)
        def race(pair):
            try:
                return self.create(*pair)
            except Problem as err:
                return str(err)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(race,[(self.task,self.actor),(task,actor)]))
        self.assertEqual(results.count('PREPAID'),1)
        with self.service.tx() as db:
            self.assertEqual(self.service.budget(db,'wallet/'+self.org)['held'],140)

    def test_mixed_ceiling_task_race(self):
        fund(self.funder,self.org,600,uid())
        task = uid()
        self.api('POST','/v1/tasks',self.owner,dict(org=self.org,project=self.org,task=task,
                 agent=task,cap_u=250),uid())
        issued = self.api('POST','/v1/keys',self.owner,dict(project=self.org,task=task,
                         scopes=['run','stop','read','files'],ttl_s=600),uid())[1]
        token = issued['token']
        def create(limit):
            try:
                return self.api('POST','/v1/sandboxes',token,dict(task=task,template='python-v1',
                    ttl_s=600,budget_u=limit),uid())[1]['resource']
            except Problem as error:
                return str(error)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(create,[200,240]))
        self.assertEqual(results.count('BUDGET'),1)
        with self.peer.tx() as db:
            b = self.peer.budget(db,'task/'+task)
            self.assertEqual((b['cap'], b['held'], b['spent']), (250,140,0))
            periods = db.execute("SELECT held FROM budgets WHERE id LIKE ?",('period/'+self.org+'/%',)).fetchall()
            self.assertEqual([r['held'] for r in periods],[140,140])
        self.api('DELETE','/v1/keys/'+issued['id'],self.owner,key=uid())
        with self.peer.tx() as db:
            self.assertEqual(self.peer.budget(db,'task/'+task)['held'],0)
            rows = db.execute("SELECT held,spent FROM budgets WHERE id LIKE ?",('period/'+self.org+'/%',)).fetchall()
            self.assertEqual([(r['held'],r['spent']) for r in rows],[(0,0),(0,0)])

    def test_concurrent_renewal_then_revoke(self):
        self.start()
        def race(item):
            i,key = item
            try:
                return self.renew(key,self.peer if i%2 else self.service)
            except Problem as err:
                return str(err)
        keys = [uid() for _ in range(8)]
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(race,enumerate(keys)))
        self.assertEqual(results.count('REVISION'),7)
        i = next(i for i,v in enumerate(results) if isinstance(v,tuple))
        self.assertEqual(self.renew(keys[i],self.peer),results[i])
        self.check(2,140,0)
        self.api('DELETE','/v1/keys/'+self.actor['id'],self.owner,key=uid())
        self.check(3,0,0)
        with self.assertRaisesRegex(Problem,'AUTH'):
            self.renew(uid())

    def test_interrupted_renewal(self):
        self.start()
        script = """
import sys,json,os
from control.pg_grants import PgRenewableService
class Crash(PgRenewableService):
    def _publish(self,*args):
        super()._publish(*args)
        os._exit(47)
dsn,owner,url,token,key=json.load(sys.stdin)
Crash(dsn,owner).request('POST',url+'/renew',token,None,key,'"1"')
"""
        key = uid()
        result = subprocess.run([sys.executable,'-B','-c',script],text=True,timeout=15,
            cwd=Path(__file__).resolve().parents[1],
            input=json.dumps([self.dsn,self.owner,self.url,self.actor['token'],key]))
        self.assertEqual(result.returncode,47)
        self.check(1,140,0)
        self.renew(key,self.peer)
        self.check(2,140,0)

    def test_active_renewal_and_duplicate_settlement(self):
        self.start()
        oid = self.submit()
        with ThreadPoolExecutor(2) as pool:
            claims = list(pool.map(jobs.claim,[self.service,self.peer]))
        self.assertEqual(claims.count(None),1)
        ticket = next(t for t in claims if t)
        self.assertEqual(ticket[0],oid)
        def runner(*args,**kwargs):
            with self.peer.tx() as db:
                deadline = db.execute("SELECT deadline FROM jobs WHERE id=?",(oid,)).fetchone()['deadline']
            self.renew(uid(),self.peer)
            self.check(2,140,0)
            with self.peer.tx() as db:
                self.assertEqual(db.execute("SELECT deadline FROM jobs WHERE id=?",(oid,)).fetchone()['deadline'],deadline)
            return dict(cpu_us=500000,wall_us=600000,peak_kib=1024,exit_code=0)
        jobs.execute(self.service,claimed=ticket,runner=runner)
        jobs.execute(self.peer,claimed=ticket,runner=runner)
        self.check(3,140,1)

    def test_real_worker_and_expiry(self):
        self.start()
        self.submit()
        self.assertTrue(jobs.execute(self.service))
        self.check(2,140,1)
        self.peer.window = 1
        try:
            self.peer.request('POST',self.url+'/renew',self.actor['token'],None,uid(),'"2"')
        finally:
            del self.peer.window
        time.sleep(1.1)
        self.service.sweep()
        self.check(4,0,1)

    def test_settlement_preserved_when_prepaid_exhausted(self):
        self.start(140)
        self.submit()
        jobs.execute(self.service,runner=lambda *a,**kw: dict(cpu_us=500000,wall_us=600000,peak_kib=1024,exit_code=0))
        self.check(2,0,1)

    def test_wrong_credential_and_active_revoke(self):
        self.start()
        token = self.api('POST','/v1/keys',self.owner,dict(project=self.org,task=self.task,
                         scopes=['run','files'],ttl_s=600),uid())[1]['token']
        with self.assertRaisesRegex(Problem,'GRANT_OWNER'):
            self.api('POST',self.url+'/renew',token,None,uid(),'"1"')
        self.submit()
        observed = []
        def cancel(*args, cancelled, **kwargs):
            observed.append(cancelled())
            self.peer.request('DELETE','/v1/keys/'+self.actor['id'],self.owner,key=uid())
            observed.append(cancelled())
            return dict(cpu_us=500000,wall_us=600000,peak_kib=1024,exit_code=0)
        jobs.execute(self.service,runner=cancel)
        self.assertEqual(observed,[False,True])
        self.peer.sweep()
        self.check(2,0,1)
        with self.service.tx() as db:
            self.assertGreater(self.service.budget(db,'box/'+self.box)['spent'],0)

    def test_revoke_before_recording(self):
        from unittest.mock import patch
        self.start()
        oid = self.submit()
        record = self.service.record_completion
        def revoke(*args):
            self.peer.request('DELETE','/v1/keys/'+self.actor['id'],self.owner,key=uid())
            record(*args)
        with patch.object(self.service,'record_completion',side_effect=revoke):
            jobs.execute(self.service)
        self.assertFalse(self.peer.post_completion(oid))
        self.peer.sweep()
        self.check(2,0,1)

    def test_stale_claim_never_launches(self):
        self.start()
        self.submit()
        ticket = jobs.claim(self.peer)
        with self.service.tx() as db:
            db.execute('UPDATE jobs SET deadline=0 WHERE id=?',(ticket[0],))
        launched = []
        jobs.execute(self.service,claimed=ticket,runner=lambda *a,**kw: launched.append(True))
        self.assertEqual(launched,[])
        self.peer.sweep()
        self.check(1,140,0)

    def test_still_live_but_too_late_to_launch(self):
        self.start()
        self.submit()
        ticket = jobs.claim(self.service)
        with self.service.tx() as db:
            db.execute("UPDATE jobs SET deadline=? WHERE id=?",(int(self.service.clock())+2,ticket[0]))
        launched = []
        jobs.execute(self.peer,claimed=ticket,runner=lambda *a,**kw: launched.append(True))
        self.assertFalse(launched)
        self.check(1,140,0)

    def test_rollback_guard(self):
        with self.assertRaisesRegex(migration.Incompatible, 'prepaid'):
            migration.migrate(self.migrator,rollback=True)

    def test_schema_required_before_startup(self):
        import psycopg
        table = "vander_prepaid.completions"
        def profile(version):
            return f"UPDATE public.profile SET backend='pg-prepaid-v{version}/linux-dev' WHERE id=1"
        cases = [
            (profile(1), profile(2), 'PROFILE'),
            (f"ALTER TABLE {table} RENAME TO legacy",
             f"ALTER TABLE vander_prepaid.legacy RENAME TO completions", 'PREPAID_SCHEMA'),
            (f"ALTER TABLE {table} ALTER COLUMN code TYPE bigint",
             f"ALTER TABLE {table} ALTER COLUMN code TYPE integer", 'PREPAID_SCHEMA'),
            (f"ALTER TABLE {table} ALTER COLUMN stopping DROP NOT NULL",
             f"ALTER TABLE {table} ALTER COLUMN stopping SET NOT NULL", 'PREPAID_SCHEMA'),
            (f"REVOKE INSERT ON {table} FROM vander_service",
             f"GRANT INSERT ON {table} TO vander_service", 'PREPAID_SCHEMA'),
            (f"GRANT UPDATE(cpu) ON {table} TO vander_service",
             f"REVOKE UPDATE(cpu) ON {table} FROM vander_service", 'PREPAID_SCHEMA'),
            (f"GRANT DELETE ON {table} TO vander_test_funder",
             f"REVOKE DELETE ON {table} FROM vander_test_funder", 'PREPAID_SCHEMA')]
        with psycopg.connect(self.admin_dsn,autocommit=True) as db:
            for change, undo, code in cases:
                with self.subTest(change=change):
                    db.execute(change)
                    try:
                        with self.assertRaisesRegex(Problem,code):
                            PgRenewableService(self.dsn,self.owner)
                    finally:
                        db.execute(undo)
        PgRenewableService(self.dsn,self.owner)

    def _pending_pair(self):
        from unittest.mock import patch
        self.start(900)
        task = uid()
        actor = self.issue(task)
        other = self.create(task,actor)
        idle_task = uid()
        idle = self.create(idle_task,self.issue(idle_task))
        pending = []
        with patch.object(self.service,'post_completion',side_effect=OSError('before posting')):
            for box, token in [(self.box,self.actor['token']),(other,actor['token'])]:
                oid = self.api('POST','/v1/sandboxes/'+box+'/commands',token,
                               dict(argv=['pwd'],timeout_s=2),uid(),'"1"')[1]['id']
                ticket = jobs.claim(self.service)
                self.assertEqual(ticket[0],oid)
                jobs.execute(self.service,claimed=ticket,runner=lambda *a,**kw:
                             dict(cpu_us=500000,wall_us=600000,peak_kib=1024,exit_code=0))
                pending.append(oid)
        with self.service.tx() as db:
            # Make the damaged debit unambiguously first, irrespective of prior tests.
            db.execute("UPDATE jobs SET deadline=1 WHERE id=?",(pending[0],))
            db.execute("UPDATE vander_prepaid.sweep_cursor SET deadline=0,job=''")
        return *pending, idle

    def _verify_repair(self, bad, good, idle):
        with self.peer.tx() as db:
            self.assertEqual(self.peer.budget(db,'box/'+idle)['held'],0)
            self.assertEqual(self.peer.budget(db,'box/'+self.box)['held'],140)
            self.assertEqual(jobs.active(db,self.box)['reason'],'SETTLEMENT_PENDING')
            self.assertIsNone(db.execute("SELECT 1 FROM journal WHERE id=?",(bad,)).fetchone())
            self.assertGreater(db.execute("SELECT debit FROM journal WHERE id=?",(good,)).fetchone()['debit'],0)
        from .__main__ import Server
        with Server(self.peer,0) as http:
            http.unhealthy = True
            http.service_actions()
            self.assertFalse(http.unhealthy)
        self.service.sweep()
        with self.peer.tx() as db:
            for oid in (bad,good):
                for table in ('samples','journal','vander_prepaid.completions'):
                    self.assertEqual(db.execute('SELECT count(*) n FROM '+table+' WHERE id=?',
                                                (oid,)).fetchone()['n'],1)
                self.assertEqual(db.execute("SELECT count(*) n FROM audit WHERE resource=? AND action='settle'",
                                            (oid,)).fetchone()['n'],1)
            paid = db.execute("SELECT sum(debit) total FROM journal WHERE id IN (?,?)",(bad,good)).fetchone()['total']
            wallet = self.peer.budget(db,'wallet/'+self.org)
            self.assertEqual((wallet['held'],wallet['spent']),(0,paid))

    def test_pending_bad_first_row(self):
        self._lease_failure(paged=False)

    def test_pending_health_across_pages(self):
        self._lease_failure(paged=True)

    def _lease_failure(self, *, paged):
        import psycopg
        from unittest.mock import patch
        from .__main__ import Server
        bad,good,idle = self._pending_pair()
        with psycopg.connect(self.admin_dsn,autocommit=True) as db:
            lease, = db.execute("SELECT lease FROM jobs WHERE id=%s",(bad,)).fetchone()
            db.execute("UPDATE vander_prepaid.completions SET lease='damaged' WHERE id=%s",(bad,))
            try:
                if paged:
                    for expected in (bad,good):
                        service = PgRenewableService(self.dsn,self.owner)
                        service.sweep_page = 1
                        with patch.object(service,'clock',lambda:time.time()+40), Server(service,0) as http:
                            http.service_actions()
                            self.assertTrue(http.unhealthy)
                            with self.assertRaisesRegex(Problem,'RECONCILIATION_UNAVAILABLE'):
                                http.admit()
                        self.assertEqual(db.execute("SELECT job FROM vander_prepaid.sweep_cursor").fetchone(),
                                         (expected,))
                else:
                    with patch.object(self.service,'clock',lambda:time.time()+40), \
                            self.assertRaisesRegex(Problem,'SETTLEMENT_PENDING'):
                        self.service.sweep()
            finally:
                db.execute("UPDATE vander_prepaid.completions SET lease=%s WHERE id=%s",(lease,bad))
        self._verify_repair(bad,good,idle)

    def test_pending_expiry_survives_bad_grant(self):
        import psycopg
        from unittest.mock import patch
        bad,good,idle = self._pending_pair()
        with psycopg.connect(self.admin_dsn,autocommit=True) as db:
            grant = db.execute("DELETE FROM vander_prepaid.active_grants WHERE box=%s RETURNING *",
                               (self.box,)).fetchone()
            try:
                with patch.object(self.service,'clock',lambda:time.time()+40), \
                        self.assertRaisesRegex(Problem,'GRANT_INVARIANT'):
                    self.service.sweep()
            finally:
                db.execute("INSERT INTO vander_prepaid.active_grants VALUES(%s,%s,%s,%s,%s)",grant)
        self._verify_repair(bad,good,idle)

    def test_cli_enrollment(self):
        import select, signal
        from http.client import HTTPConnection
        self.start()
        command = [sys.executable,'-B','-m','control','--provisioned','--tenant-schema','expanded',
                   '--renewable-grants','--backend','linux-dev','--port','0']
        env = dict(os.environ, VANDER_DB=self.dsn, VANDER_OWNER=self.owner)
        with subprocess.Popen(command,env=env,stdout=subprocess.PIPE,text=True) as child:
            try:
                self.assertTrue(select.select([child.stdout],[],[],12)[0])
                line = child.stdout.readline()
                self.assertTrue(line.startswith('Vander linux-dev listening on http://127.0.0.1:'))
                conn = HTTPConnection('127.0.0.1',int(line.rsplit(':',1)[1]),timeout=6)
                try:
                    conn.request('POST',self.url+'/renew',headers={
                        'Authorization': 'Bearer '+self.actor['token'],
                        'Idempotency-Key': uid(), 'If-Match': '"1"'})
                    self.assertEqual(conn.getresponse().status,202)
                finally:
                    conn.close()
            finally:
                child.send_signal(signal.SIGINT)
                child.wait(timeout=12)
        self.assertEqual(child.returncode,0)
        self.check(2,140,0)

    def test_two_workers_replay_one_ticket(self):
        self.start()
        self.submit()
        ticket = jobs.claim(self.peer)
        launches = []
        def runner(*args,**kwargs):
            launches.append(1)
            return dict(cpu_us=500000,wall_us=600000,peak_kib=1024,exit_code=0)
        def run(service):
            return jobs.execute(service,claimed=ticket,runner=runner)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(run,[self.service,self.peer]))
        self.assertEqual(launches,[1])
        self.check(2,140,1)

    def test_http_renewed_by_another_controller(self):
        from http.client import HTTPConnection
        from threading import Thread
        from .__main__ import Server
        self.start()
        key = uid()
        with Server(self.peer,0) as http:
            thread = Thread(target=http.serve_forever)
            thread.start()
            try:
                conn = HTTPConnection('127.0.0.1', http.server_port, timeout=8)
                try:
                    conn.request('POST',self.url+'/renew',headers={
                        'Authorization': 'Bearer '+self.actor['token'],
                        'Idempotency-Key': key, 'If-Match': '"1"'})
                    response = conn.getresponse()
                    self.assertEqual((response.status,json.loads(response.read())),self.renew(key))
                finally:
                    conn.close()
            finally:
                http.shutdown()
                thread.join()
        self.check(2,140,0)

    def test_atomic_interrupted_posting(self):
        from unittest.mock import patch
        self.start()
        oid = self.submit()
        with patch.object(self.service,'renew',side_effect=RuntimeError('after debit')):
            jobs.execute(self.service)
        self.check(1,140,0)
        with self.assertRaisesRegex(Problem,'BUSY'):
            self.submit()
        with self.peer.tx() as db:
            self.assertEqual(jobs.active(db,self.box)['reason'],'SETTLEMENT_PENDING')
        restarted = PgRenewableService(self.dsn,self.owner)
        with ThreadPoolExecutor(2) as pool:
            result=list(pool.map(lambda service: service.post_completion(oid),[self.peer,restarted]))
        self.assertCountEqual(result,[True,False])
        self.assertFalse(restarted.post_completion(oid))
        self.check(2,140,1)
        with restarted.tx() as db:
            for table in ('samples','journal','vander_prepaid.completions'):
                self.assertEqual(db.execute('SELECT count(*) n FROM '+table+' WHERE id=?',(oid,)).fetchone()['n'],1)
            self.assertEqual(db.execute("SELECT count(*) n FROM audit WHERE resource=? AND action='settle'",(oid,)).fetchone()['n'],1)

    def test_pending_month_boundary(self):
        from unittest.mock import patch
        from datetime import datetime, timezone
        from .store import day
        now = int(datetime(2027,2,1,tzinfo=timezone.utc).timestamp())-20
        with patch.object(self.service,'clock',lambda:now), patch.object(self.peer,'clock',lambda:now):
            self.actor = self.api('POST','/v1/keys',self.owner,dict(project=self.org,task=self.task,
                scopes=['run','stop','files','read'],ttl_s=600),uid())[1]
            self.start()
            oid = self.submit()
            ticket = jobs.claim(self.service)
            with patch.object(self.service,'post_completion',side_effect=OSError('before posting')):
                jobs.execute(self.service,claimed=ticket,runner=lambda *a,**kw:
                             dict(cpu_us=500000,wall_us=600000,peak_kib=1024,exit_code=0))
            old = day(now)
            now += 22
            self.check(1,140,0)
            self.peer.sweep()
            self.peer.sweep()
            jobs.execute(self.peer,claimed=ticket,runner=lambda *a,**kw:self.fail('duplicate launch'))
            self.check(2,0,1)
            with self.peer.tx() as db:
                spent = self.peer.budget(db,'task/'+self.task)['spent']
                for period in (old,old[:7]):
                    b = self.peer.budget(db,'period/'+self.org+'/'+period)
                    self.assertEqual((b['held'],b['spent']),(0,spent))
                self.assertIsNone(self.peer.budget(db,'period/'+self.org+'/'+day(now)))
