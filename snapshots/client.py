"""User-side text checkpoints. Use one private database per control-plane installation."""
from contextlib import contextmanager
import json

def identity(client):
    who=client.system()
    return json.dumps([who[k] for k in ('org','project','agent','task','mode')]),who['task']

def seal(client,store,box,seed=0,retention=3600):
    tenant,_=identity(client)
    frozen=client.inspect(box)
    if frozen['state']!='PAUSED':
        raise ValueError('pause first')
    node=store.create(tenant,seed,'text-v1')
    try:
        for item in client.tree(box)['files']:
            path=item['path']
            store.write(tenant,node,path,client.read(box,path).encode())
        if frozen!=client.inspect(box):
            raise RuntimeError('workspace changed')
        return store.checkpoint(tenant,node,retention=retention)
    finally:
        store.delete(tenant,node)
        store.sweep()

@contextmanager
def restore(client,store,checkpoint,budget_u,request_id):
    tenant,task=identity(client)
    node=store.fork(tenant,checkpoint,profile='text-v1')
    try:
        names=list(store.db.execute('SELECT path FROM files WHERE tenant=? AND id=? ORDER BY path',(tenant,node)))
        with client.sandbox(task=task,budget_u=budget_u,key=request_id) as box:
            for row in names:
                path=row['path']
                client.write(box,path,store.read(tenant,node,path).decode())
            yield box
    finally:
        store.delete(tenant,node)
        store.sweep()
