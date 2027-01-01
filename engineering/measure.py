"""Closed-loop, single-client Linux HTTP benchmark on disposable databases only."""
import json
import os
import platform
import resource
import sys
import tempfile
import threading
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from clients.vander import Client
from control.__main__ import Server
from control.store import uid
from control.service import Service
from control.operator import provision
from control.test_measured import PRICE
from control.evidence import export,verify

def trial(service,url):
    times=[]
    def timed(fn,*args):
        start=time.monotonic_ns()
        result=fn(*args)
        times.append((time.monotonic_ns()-start)//1000)
        return result
    task=uid()
    provision(service,task,task,task,task,20000)
    owner=Client(service.owner,url)
    key=owner.issue(task,task)
    c=Client(key['token'],url)
    try:
        box=timed(c.create,task,10000)['resource']
        try:
            timed(c.write,box,'data.json','[1,2,3]')
            frames=timed(list,c.run(box,['json-summary','data.json']))
            assert frames[-1]['exit_code']==0 and json.loads(frames[0]['data'])['sum']==6
            timed(c.pause,box)
            timed(c.resume,box)
            sample=c.samples(box)['items'][0]
        finally:
            timed(c.stop,box)
        receipt=timed(c.receipt,task)
        secret=uid().encode()
        net=verify(export(service,task,secret),task,secret)
        assert net==receipt['net_u'] and net<=10000 and c.request('GET','/balance')['held_u']==0
        return times+[sample['cpu_us'],sample['wall_us'],sample['peak_kib'],net]
    finally:
        owner.revoke(key['id'])

def main():
    if not __debug__ or sys.platform!='linux' or os.geteuid()==0:
        raise RuntimeError('Require unprivileged Linux and enabled checks')
    from control.reuse import SerialPostgres
    reuse=sys.argv[1:]==['--reuse']
    pg=reuse or sys.argv[1:]==['--pg']
    if pg and not os.getenv('PG_CLUSTER_CONF_ROOT'):
        raise RuntimeError('Use pg_virtualenv')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'bench.db'
        if pg:
            import psycopg
            db='bench_'+uid()
            with psycopg.connect('dbname=postgres',autocommit=True) as conn:
                conn.execute('CREATE DATABASE '+db)
            path='postgresql:///'+db
        s=(SerialPostgres if reuse else Service)(path,uid(),mode='linux-dev',prices=PRICE)
        with Server(s) as server:
            url=f'http://127.0.0.1:{server.server_port}'
            thread=threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                t=time.monotonic()
                data=[trial(s,url) for _ in range(20)]
                elapsed=time.monotonic()-t
            finally:
                server.shutdown()
                thread.join()
                if reuse:
                    s.close()
        metrics='create_us upload_us stream_us pause_us resume_us terminate_us receipt_us cpu_us wall_us peak_kib shadow_u'.split()
        size=path.stat().st_size if not pg else None
        print(json.dumps(dict(profile='reused' if reuse else 'postgres' if pg else 'sqlite',kernel=platform.release(),
            prices=PRICE,records=data,fields=metrics,elapsed_s=elapsed,database_bytes=size,
            tasks_per_s=len(data)/elapsed,server_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            nearest_rank={name:[sorted(values)[i] for i in (9,18,19)]
                          for name,values in zip(metrics,zip(*data),strict=True)})))

if __name__=='__main__':
    main()
