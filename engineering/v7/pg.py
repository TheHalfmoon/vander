"""Disposable two-project PG18 ownership and failover drill."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import http.client
import json
import os
import select
import subprocess
import time
import unittest
from unittest.mock import Mock
import psycopg
from psycopg import sql

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from engineering.v6.pg_cutover import fixture,verify,rollback_reader
from control import dispatch,jobs,migration,operator,team
from control.service import Service
from control.store import uid,Problem
from control.policy import Limits


def controller_loss(service, token, task):
    from control.test_witness import Supervisor
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    case=Supervisor("test_worker_disappearance")
    case.key=Ed25519PrivateKey.generate()
    case.public=case.key.public_key().public_bytes_raw()
    case.service,case.token=service,token
    case.create_box(task)
    env=dict(os.environ,VANDER_OWNER=service.owner,VANDER_DB=service.path)
    args=[sys.executable,'-B','-m','control','--backend','linux-dev','--port','0',
          '--provisioned','--tenant-schema','expanded']
    with subprocess.Popen(args,stdout=subprocess.PIPE,env=env) as server:
        try:
            assert select.select([server.stdout],[],[],15)[0]
            port=int(server.stdout.readline().rsplit(b':',1)[1])
            def submit(name):
                conn=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
                try:
                    conn.request('POST',case.url+'/commands',json.dumps(dict(argv=[name],timeout_s=3)),
                                 {'Authorization':'Bearer '+token,'Content-Type':'application/json',
                                  'Idempotency-Key':uid(),'If-Match':'"1"'})
                    response=conn.getresponse()
                    assert response.status==202,response.status
                    return json.loads(response.read())['id']
                finally:
                    conn.close()
            def crash():
                server.kill()
                assert server.wait(timeout=3)==-9
            case.submit=submit
            case.after_launch=crash
            case.disappear()
            assert server.returncode==-9
        finally:
            if server.poll() is None:
                server.kill()
            case.doCleanups()


def main():
    previous=Path(sys.argv[1]).resolve()
    verify(previous)
    check=unittest.TestCase()
    admin,urls=fixture()
    records=[]
    for project in ('alpha','bravo'):
        task=project+'-task'
        operator.provision(admin,task,project,project+'-agent','company',5000)
        team.assign(admin,project,'alice','developer')
        key=team.issue(admin,project,'alice',task,uid())
        b=admin.request('POST','/v1/sandboxes',key['token'],dict(
            task=task,ttl_s=300,budget_u=500,template='python-v1'),uid())[1]['resource']
        records.append((project,key['token'],b))
    assert migration.migrate(urls['migrate6'])
    dispatch.install(admin.path)
    with check.assertRaises(migration.Incompatible):
        migration.migrate(urls['migrate6'],rollback=True)
    workers=[]
    for project,_,_ in records:
        password=uid()
        with psycopg.connect(admin.path) as db:
            db.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {} IN ROLE vander_claimant').format(
                sql.Identifier(project),sql.Literal(password)))
            db.execute("""INSERT INTO dispatch.binding(principal,login,project,seconds)
                          SELECT oid,rolname,%s,3 FROM pg_roles WHERE rolname=%s""",(project,project))
            dsn=f"postgresql://{project}:{password}@localhost:{db.info.port}/{db.info.dbname}"
        with psycopg.connect(dsn,autocommit=True) as db:
            for query in ['SELECT payload FROM jobs','SELECT * FROM dispatch.ticket',
                          'UPDATE jobs SET state=\'running\'','DELETE FROM journal',
                          'SET ROLE vander_service','SET ROLE vander_dispatch_owner',
                          'UPDATE dispatch.binding SET enabled=true']:
                with check.assertRaises(psycopg.errors.InsufficientPrivilege):
                    db.execute(query)
        s=Service(urls['client6'],admin.owner,mode='linux-dev',bootstrap=False,limits=Limits(2,6))
        dispatch.Dispatcher(s,dsn)
        workers.append(s)

    def queue(index):
        _,token,box=records[index]
        return workers[index].request('POST','/v1/sandboxes/'+box+'/commands',token,
            dict(argv=['pwd'],timeout_s=3),uid(),'"1"')[1]['id']

    a,b=workers
    controller_loss(a,records[0][1],'alpha-task')
    one,two=queue(0),queue(1)
    assert not a.dispatcher.claim(a,two) and not b.dispatcher.claim(b,one)
    with check.assertRaisesRegex(Problem,'WORKER_BINDING'):
        jobs.claim(admin)
    with check.assertRaisesRegex(Problem,'DRAIN_REQUIRED'):
        dispatch.install(admin.path,reverse=True)
    with psycopg.connect(a.dispatcher.dsn) as db:
        assert db.execute('SELECT * FROM dispatch.take(%s,%s)',(a.dispatcher.epoch,one)).fetchone()
        db.rollback()
    with ThreadPoolExecutor(4) as pool:
        wins=list(filter(None,pool.map(lambda _:jobs.claim(a),range(4))))
    assert len(wins)==1 and wins[0][0]==one
    with psycopg.connect(admin.path,autocommit=True) as db:
        db.execute('GRANT vander_service TO alpha')
        with a.job_tx(one) as tx:
            assert a.dispatcher.duration(tx,one,wins[0][1]) is None
        db.execute('REVOKE vander_service FROM alpha')
    spy=Mock(side_effect=AssertionError('duplicate spawn'))
    jobs.execute(b,claimed=wins[0],runner=spy)
    spy.assert_not_called()
    def duplicate(*args,**kwargs):
        from runner.worker import run
        jobs.execute(a,claimed=wins[0],runner=spy)
        spy.assert_not_called()
        return run(*args,**kwargs)
    assert jobs.execute(a,claimed=wins[0],runner=duplicate)
    jobs.execute(a,claimed=wins[0],runner=spy)
    spy.assert_not_called()
    with psycopg.connect(admin.path) as db:
        for table in ('journal','samples'):
            assert db.execute('SELECT count(*) FROM '+table+' WHERE id=%s',(one,)).fetchone()==(1,)
        assert db.execute("""SELECT count(*) FROM audit a JOIN outbox o ON a.id=o.event
                            WHERE a.action='claim' AND a.resource=%s""",(one,)).fetchone()==(1,)
    # Lose one committed claim before dispatch. No second owner can recover the payload.
    with psycopg.connect(b.dispatcher.dsn) as db:
        ticket=db.execute('SELECT * FROM dispatch.take(%s,%s)',(b.dispatcher.epoch,two)).fetchone()
        assert ticket[0]==two
    assert not jobs.claim(b)
    from control.test_witness import scoped_rotation
    three=scoped_rotation(a,records[0][1],'alpha-task',admin.path)
    with check.assertRaises(psycopg.errors.InsufficientPrivilege):
        jobs.claim(a)
    admin.sweep()
    a.sweep()
    with psycopg.connect(admin.path) as db:
        assert db.execute("SELECT count(*) FROM dispatch.ticket").fetchone()==(0,)
        assert db.execute("SELECT state FROM jobs WHERE id=%s",(two,)).fetchone()==('failed',)
        assert db.execute("SELECT state,reason FROM jobs WHERE id=%s",(three,)).fetchone()==('failed','WITNESSED_STOP')
        assert not db.execute("SELECT 1 FROM journal WHERE id=%s",(three,)).fetchone()
        credentials=db.execute("SELECT * FROM credentials ORDER BY id").fetchall()
        now=int(time.time())
        expected={r[0] for r in db.execute("SELECT event FROM outbox WHERE delivered=0")}
        held=db.execute("SELECT id FROM audit WHERE action='claim' AND resource=%s",(one,)).fetchone()[0]
        db.execute("INSERT INTO deliveries VALUES(%s,%s,%s)",(held,uid(),now+60))
    with check.assertRaisesRegex(Problem,'ACTIVE_WORKER'):
        dispatch.install(admin.path,reverse=True)
    with psycopg.connect(admin.path) as db:
        db.execute('UPDATE dispatch.binding SET enabled=false')
    dispatch.install(admin.path,reverse=True)
    migration.preflight(urls['client6'])
    assert migration.migrate(urls['migrate6'],rollback=True)
    migration.preflight(urls['client6'],previous=True)
    rollback_reader(previous,urls['dispatch6'],admin.owner,now,expected,held)
    with psycopg.connect(admin.path) as db:
        assert credentials==db.execute("SELECT * FROM credentials ORDER BY id").fetchall()
        assert not db.execute("SELECT 1 FROM outbox WHERE delivered=0").fetchone()
    print('PASS signed previous-reader delivery',len(expected))
    print('PASS PG18 scoped claims, rollback, contention, disappearance, stale settlement, quarantine, reversal')


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    main()
