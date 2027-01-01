"""Use pg_virtualenv only. Each cohort has its own new PostgreSQL database."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json,os,time,resource
from .service import Service,uid,Problem
from .reuse import SerialPostgres
from .pool import PooledPostgres
from .policy import Limits
from .operator import provision
from . import jobs

def account(s,org=None):
    task=uid()
    provision(s,task,task,task,org or task,250)
    key=s.request('POST','/v1/keys',s.owner,dict(task=task,project=task,
        scopes=['run','read','stop','files'],ttl_s=3600),uid())[1]['token']
    return task,key

def create(s,pair,key):
    task,token=pair
    return s.request('POST','/v1/sandboxes',token,dict(task=task,template='python-v1',
                     ttl_s=600,budget_u=200),key)[1]['resource']

def isolation(s):
    one,two=account(s),account(s)
    with ThreadPoolExecutor(2) as pool:
        with s.tx(shared=True) as db:
            s.lock_task(db,one[0])
            waiting=pool.submit(create,s,one,'wait')
            other=pool.submit(create,s,two,'free')
            other.result(timeout=4)
            assert not waiting.done()
        waiting.result(timeout=3)
    org=uid()
    pairs=[account(s,org) for _ in range(8)]
    def race(pair):
        try:
            return create(s,pair,uid())
        except Problem as e:
            assert e.body['code']=='BUDGET'
    with ThreadPoolExecutor(8) as pool:
        assert sum(bool(x) for x in pool.map(race,pairs))==1
    with s.tx() as db:
        assert s.budget(db,'org/'+org)['held']==140

def dispatch(s,url):
    peers=[s,PooledPostgres(url,s.owner,mode='linux-dev',bootstrap=False,limits=s.limits)]
    try:
        batch=[]
        for _ in range(6):
            pair=account(s)
            box=create(s,pair,uid())
            path='/v1/sandboxes/'+box
            job=s.request('POST',path+'/commands',pair[1],dict(argv=['stream-demo'],timeout_s=3),uid(),'"1"')[1]
            batch.append((pair[1],path,job['id']))
        with ThreadPoolExecutor(6) as pool:
            for _ in range(4):
                list(pool.map(jobs.execute,peers*3))
                if all(s.request('GET','/v1/operations/'+oid,token)[1]['status']=='succeeded' for token,path,oid in batch):
                    break
        for token,path,oid in batch:
            assert s.request('GET','/v1/operations/'+oid,token)[1]['status']=='succeeded'
            assert len(s.request('GET',path+'/samples',token)[1]['items'])==1
            s.request('DELETE',path,token,key=uid())
            assert s.request('GET','/v1/balance',token)[1]['held_u']==0
        with s.tx() as db:
            assert db.execute("SELECT count(*) n FROM journal WHERE reason='linux-dev'").fetchone()['n']==6
    finally:
        peers[1].close()

def cohort(pg,kind,n):
    name='v3_'+uid()
    with pg.connect('dbname=postgres',autocommit=True) as conn:
        conn.execute('CREATE DATABASE '+name)
    url='postgresql:///'+name
    s=kind(url,uid(),mode='linux-dev',limits=Limits(3,6))
    try:
        users=[account(s) for _ in range(6)]
        barrier=Barrier(6)
        def lane(pair):
            barrier.wait(timeout=10)
            samples=[]
            for i in range(n):
                start=time.perf_counter_ns()
                key=uid()
                box=create(s,pair,key)
                assert create(s,pair,key)==box
                s.request('DELETE','/v1/sandboxes/'+box,pair[1],key=uid())
                assert s.request('GET','/v1/balance',pair[1])[1]['held_u']==0
                samples.append((time.perf_counter_ns()-start)//1000)
            return samples
        before=time.process_time()
        start=time.perf_counter()
        with ThreadPoolExecutor(6) as pool:
            raw=list(pool.map(lane,users))
        elapsed=time.perf_counter()-start
        cpu=time.process_time()-before
        ordered=sorted(x for lane in raw for x in lane)
        with s.tx() as db:
            assert db.execute("SELECT count(*) n FROM boxes").fetchone()['n']==6*n
            size=db.execute("SELECT pg_database_size(current_database()) n").fetchone()['n']
        print(json.dumps(dict(driver=kind.__name__,workers=6,iterations=n,elapsed_s=elapsed,
              process_cpu_s=cpu,rss_high_water_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
              database_bytes=size,cycles_s=6*n/elapsed,raw_us=raw,
              percentiles_us=[ordered[(len(ordered)*i+99)//100-1] for i in (50,95,99)])),flush=True)
        if kind is PooledPostgres:
            isolation(s)
            dispatch(s,url)
            print('PASS simultaneous tasks, shared ancestor denial and six unique settlements across two services')
    finally:
        if hasattr(s,'close'):
            s.close()

if __name__=='__main__':
    if not __debug__ or not os.getenv('PG_CLUSTER_CONF_ROOT') or not os.getenv('PGPORT'):
        raise RuntimeError('Use pg_virtualenv')
    import psycopg
    for driver in (Service,SerialPostgres,PooledPostgres):
        cohort(psycopg,driver,60)
