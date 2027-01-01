"""Export and verify a local, operator-authenticated task statement."""
import hashlib
import hmac
import json
from .store import DEN,need

def body(data):
    return json.dumps(data,sort_keys=True,separators=(',',':')).encode()

def signature(key,data):
    need(type(key) is bytes and len(key)>=32)
    return hmac.digest(key,b'vander-task-v1\0'+body(data),hashlib.sha256).hex()

def export(service,task,key):
    from .owners import hosted
    with service.tx() as db:
        need(not hosted(db) and not getattr(service,'require_identity',False),403,'OWNER_MFA')
        need(key is not None,503,'SIGNING_DISABLED')
        need(db.execute('SELECT id FROM tasks WHERE id=?',(task,)).fetchone(),404,'TASK')
        receipt=service.read(db,'/v1/tasks/'+task+'/receipt',task,['read'],{})
        entries=[dict(r) for r in db.execute("""SELECT j.* FROM journal j JOIN boxes b
            ON b.id=j.box WHERE b.task=? ORDER BY j.id""",(task,))]
        caps={r['id']:r['cap'] for r in db.execute("""SELECT b.id,u.cap FROM boxes b JOIN budgets u
            ON u.id='box/'||b.id WHERE b.task=?""",(task,))}
        samples=[dict(r) for r in db.execute("""SELECT s.* FROM samples s JOIN jobs j ON s.id=j.id
            JOIN boxes b ON j.box=b.id WHERE b.task=? ORDER BY s.id""",(task,))]
        credits=[dict(r) for r in db.execute('''SELECT c.* FROM credits c JOIN journal j ON c.reversal=j.id
            JOIN boxes b ON j.box=b.id WHERE b.task=? ORDER BY c.reversal,c.original''',(task,))]
        data=dict(backend=service.mode,receipt=receipt,entries=entries,samples=samples,caps=caps,credits=credits)
        if service.mode=='firecracker-dev':
            data['vm_bindings']={r['box']:dict(epoch=r['epoch'],boot=r['boot']) for r in db.execute(
                """SELECT v.box,v.epoch,v.boot FROM vm_sessions v JOIN boxes b ON b.id=v.box
                   WHERE b.task=? ORDER BY v.box""",(task,))}
            data['meter']=[dict(row) for row in db.execute("""SELECT m.* FROM vm_samples m JOIN boxes b
                ON m.box=b.id WHERE b.task=? ORDER BY m.box,m.n""",(task,))]
        result=dict(data=data,mac=signature(key,data))
        verify(result,task,key)
        return result

def verify(statement,task,key):
    data=statement['data']
    need(hmac.compare_digest(signature(key,data),statement['mac']),400,'SIGNATURE')
    r=data['receipt']
    need(r['task']==task and len(data['entries'])==r['receipt_version'])
    samples={x['id']:x for x in data['samples']}
    need(len(samples)==len(data['samples']))
    totals={}
    last={}
    for sample in data.get('meter',[]):
        box=sample['box']
        need(data['backend']=='firecracker-dev' and box in data['caps'])
        prev=last.get(box)
        need(all(type(sample[k]) is int and sample[k]>=0 for k in
                 ('cpu','ram','storage','size','pids','elapsed','peak','n')))
        if prev:
            dt=sample['elapsed']-prev['elapsed']
            need(0<dt<=15000000 and sample['cpu']>=prev['cpu'] and sample['n']==prev['n']+1)
            if sample['action']=='restart':
                need(not prev['pids'] and prev['size']>0 and sample['pids']>0 and sample['size']==0)
            need(sample['ram']==prev['ram']+dt*(256 if prev['pids'] or sample['action']=='restart' else 0))
            need(sample['storage']==prev['storage']+dt*((prev['size']+1048575)//1048576))
            need(prev['action']!='stop')
        else:
            need(sample['n']==1 and sample['action']=='boot' and sample['pids']>0)
            need(sample['ram']==256*sample['elapsed'] and sample['storage']==0)
        last[box]=sample
    storage={}
    seen=set()
    for e in data['entries']:
        need(e['id'] not in seen)
        seen.add(e['id'])
        if e['reason']=='linux-dev':
            m=samples.pop(e['id'])
            need(data['backend']=='linux-dev' and e['cpu']==m['cpu_us'] and
                 e['ram']==((m['peak_kib']+1023)//1024)*m['wall_us'])
        elif e['reason']=='firecracker-dev':
            m=last.pop(e['box'])
            need(m['action']=='stop' and m['pids']==0 and e['id']=='vm/'+e['box'])
            need(e['cpu']==m['cpu'] and e['ram']==m['ram'])
            storage[(e['box'],e['day'])]=m['storage']
        elif e['reason']=='simulated':
            need(data['backend'] in ('simulation','linux-fixture'))
        else:
            need(e['cpu']==e['ram']==0 and ((e['reason']=='start' and e['debit']==0) or
                 (e['reason']=='refund' and e['debit']<0)))
        g=totals.setdefault((e['box'],e['day']),[0,0,0,0])
        g[0]+=e['cpu']
        g[1]+=e['ram']
        g[2]+=max(e['debit'],0)
        g[3]+=max(-e['debit'],0)
    ledger={x['id']:x for x in data['entries']}
    allocated={}
    for link in data['credits']:
        a,b=ledger[link['original']],ledger[link['reversal']]
        need(a['debit']>0>b['debit'] and (a['box'],a['day'])==(b['box'],b['day']))
        need(type(link['amount']) is int and link['amount']>0)
        for item in (a,b):
            k=item['id']
            allocated[k]=allocated.get(k,0)+link['amount']
            need(allocated[k]<=abs(item['debit']))
    need(all(x['debit']>=0 or allocated.get(x['id'])==-x['debit'] for x in ledger.values()))
    gross=net=0
    caps=dict(data['caps'])
    for a in r['attempts']:
        spent=0
        for p in a['periods']:
            cpu,ram,charge,refund=totals.pop((a['sandbox'],p['utc_day']))
            stored=storage.pop((a['sandbox'],p['utc_day']),0)
            q,rem=divmod(cpu*1024*r['cpu_u_per_hour']+ram*r['ram_u_per_gib_hour']+stored*r['stored_u_per_gib_hour'],DEN)
            need(q==charge==p['gross_u'] and refund==p['refund_u']<=q and rem==p['residual'])
            need(cpu==p['cpu_us'] and ram==p['ram_mib_us'] and p['stored_mib_us']==stored and p['absorbed_u']==0)
            net+=charge-refund
            spent+=charge
        need(0<=spent<=caps.pop(a['sandbox']))
        gross+=spent
    need(not storage and all(m['action']!='stop' for m in last.values()))
    need(not totals and not caps and not samples and gross<=r['cap_u'] and r['net_u']==net)
    return net

def archive(service,task,key):
    """Persist an authenticated, non-collectible invoice, one per closed revision."""
    statement=export(service,task,key)
    data=statement['data']
    receipt=data['receipt']
    version=receipt['receipt_version']
    with service.tx() as db:
        current=service.read(db,'/v1/tasks/'+task+'/receipt',task,['read'],{})
        need(current==receipt,409,'REVISION_CHANGED')
        gross=0
        for attempt in receipt['attempts']:
            box=attempt['sandbox']
            expected=sum(p['gross_u'] for p in attempt['periods'])
            gross+=expected
            budget=service.budget(db,'box/'+box)
            rows=db.execute('SELECT * FROM movements WHERE box=? ORDER BY seq',(box,)).fetchall()
            held=spent=0
            for i,row in enumerate(rows,1):
                need(row['seq']==i and abs(row['delta_hold'])==service.hold and
                     0<=row['delta_spent']<=max(0,-row['delta_hold']),409,'MOVEMENT')
                held+=row['delta_hold']
                spent+=row['delta_spent']
                need(held in (0,service.hold) and held+spent<=budget['cap'],409,'HOLD')
            need(rows and held==budget['held']==0 and spent==budget['spent']==expected,409,'HISTORY')
        total=service.budget(db,'task/'+task)
        need(total['spent']==gross and total['held']==0,409,'TASK_TOTAL')
        sums={r['account']:int(r['n']) for r in db.execute("""
            SELECT account,sum(amount) n FROM postings p JOIN boxes b ON b.id=p.box
            WHERE b.task=? GROUP BY account""",(task,))}
        net=receipt['net_u']
        need(sums==dict(prepaid=-net,usage=net),409,'UNBALANCED')
        raw=body(statement).decode()
        db.execute('INSERT INTO statements VALUES(?,?,?) ON CONFLICT DO NOTHING',(task,version,raw))
        saved=db.execute('SELECT document FROM statements WHERE task=? AND version=?',(task,version)).fetchone()
        need(saved['document']==raw,409,'ARCHIVE_CONFLICT')
        return dict(task=task,version=version,gross_u=gross,credits_u=gross-net,net_u=net,
                    collectible=False,mac=statement['mac'])

def history(service,task,version,key):
    with service.tx() as db:
        row=db.execute('SELECT document FROM statements WHERE task=? AND version=?',(task,version)).fetchone()
        need(row,404,'NOT_FOUND')
        statement=json.loads(row['document'])
        verify(statement,task,key)
        need(statement['data']['receipt']['receipt_version']==version)
        return statement
