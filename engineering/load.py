"""SQLite local service contention. No socket, guest or live funds."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json,sqlite3,sys,tempfile,time
from pathlib import Path
from threading import local
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from control.service import Service,uid

class Timed(Service):
    thread=local()
    @contextmanager
    def tx(self,*args,**kwargs):
        start=time.perf_counter_ns()
        with super().tx(*args,**kwargs) as db:
            self.thread.acquisition=(time.perf_counter_ns()-start)//1000
            yield db

def workload(workers):
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'lab'
        app=Timed(path,uid(),fifo='--fifo' in sys.argv)
        key=app.request('POST','/v1/keys',app.owner,dict(project='demo',task='demo-task',
            ttl_s=1800,scopes=['read','run','stop']),uid())[1]['token']
        rows=[]
        def request(method,url,data=None):
            start=time.perf_counter_ns()
            out=app.request(method,'/v1/'+url,key,data,uid(),'"1"')[1]
            rows.append([(time.perf_counter_ns()-start)//1000,app.thread.acquisition])
            return out
        def work(i):
            bid=request('POST','sandboxes',dict(task='demo-task',template='python-v1',budget_u=500,ttl_s=600))['resource']
            url='sandboxes/'+bid
            for _ in range(3):
                request('POST',url+'/commands',dict(argv=['pwd'],timeout_s=1))
            request('DELETE',url)
        initial=path.stat().st_size
        start=time.perf_counter()
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(work,range(100)))
        elapsed=time.perf_counter()-start
        receipt=app.request('GET','/v1/tasks/demo-task/receipt',key)[1]
        assert receipt['net_u']==3700 and len(receipt['attempts'])==100
        assert len(rows)==500
        return dict(workers=workers,rps=round(len(rows)/elapsed,2),growth=path.stat().st_size-initial,
            percentiles_us=[[sorted(col)[i] for i in (249,474,494)] for col in zip(*rows)],raw_us=rows)

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Enable assertions')
    print(json.dumps(dict(sqlite=sqlite3.sqlite_version,results=[workload(n) for n in (1,8)])))
