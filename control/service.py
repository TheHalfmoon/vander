"""Task-scoped control plane. The simulator cannot execute guest or host code."""
import json
import re
import secrets
from . import jobs
from .store import Problem,Store,day,digest,need,uid,validate

def box_view(b):
    return {k:b[k] for k in ('id','state','revision')}

def operation(row):
    return dict(id=row['id'],resource=row['box'],status='succeeded',error=None)

def outcome(op,job,box):
    result=operation(op)
    if job:
        if job['state'] in ('succeeded','failed'):
            result.update(status=job['state'],error=job['reason'])
        else:
            result.update(status='pending',error=job['reason'])
    elif op['action']=='terminate' and box['state']=='STOPPING':
        result['status']='pending'
    return result

def simulate(db,bid,argv,linux=False,timeout=2):
    def output(kind,value,fallback):
        if linux:
            from .linux import run
            return run(kind,value,timeout)[0]
        return fallback
    out,err,code='','',0
    if argv[0]=='echo':
        out=output('echo',' '.join(argv[1:]),' '.join(argv[1:])+'\n')
    elif argv==['pwd']:
        out=output('pwd','','/workspace\n')
    elif argv[0] in ('cat','python','python3') and len(argv)==2:
        f=db.execute('SELECT content FROM files WHERE box=? AND path=?',(bid,argv[1])).fetchone()
        if not f:
            err,code='File missing',1
        elif argv[0]=='cat':
            out=output('cat',f['content'],f['content'])
        elif f['content'].strip() in ("print('ok')",'print("ok")'):
            out=output('quickstart',f['content'],'ok\n')
        else:
            err,code='Simulation supports the quickstart only',126
    elif argv==['pip','install','--no-index','--find-links=/wheels','idna==3.10']:
        out='Simulated offline package check only\n'
    else:
        raise Problem(422,'UNSUPPORTED_COMMAND')
    return [dict(seq=1,channel='stderr' if err else 'stdout',data=err or out,exit_code=None),
            dict(seq=2,channel='exit',data='',exit_code=code)]

class Service(Store):
    linux=False
    auto_wake=False

    def getbox(self,db,bid,task):
        b=db.execute('SELECT * FROM boxes WHERE id=? AND task=?',(bid,task)).fetchone()
        need(b,404,'NOT_FOUND')
        return b

    def stop(self,db,b,terminate):
        db.execute('DELETE FROM sleepers WHERE box=?',(b['id'],))
        job=jobs.active(db,b['id'])
        if job and not jobs.request_stop(self,db,job,'STOPPED'):
            if terminate and b['state']!='STOPPING':
                db.execute("UPDATE boxes SET state='STOPPING',revision=revision+1 WHERE id=?",(b['id'],))
            return
        self.release(db,b)
        bid=b['id']
        if terminate:
            db.execute('DELETE FROM files WHERE box=?',(bid,))
            db.execute("UPDATE operations SET frames=NULL WHERE box=?",(bid,))
        db.execute('UPDATE boxes SET state=?,revision=revision+1 WHERE id=?',
                   ('TERMINATED' if terminate else 'PAUSED',bid))

    def sweep(self):
        with self.tx() as db:
            self.reconcile(db,int(self.clock()))

    def reconcile(self,db,now,task=None):
        jobs.reconcile(self,db,now,task)
        query="""SELECT * FROM boxes WHERE state NOT IN ('TERMINATED','STOPPING') AND expires<=?
            UNION SELECT * FROM boxes WHERE state='READY' AND touched<=?
            UNION SELECT * FROM boxes WHERE state='READY' AND hold_day<?
            UNION SELECT * FROM boxes WHERE state='READY' AND hold_day>?"""
        params=(now,now-self.idle,day(now),day(now))
        if task:
            query='SELECT * FROM ('+query+') AS due WHERE task=?'
            params+=(task,)
        for b in db.execute(query,params).fetchall():
            expired=b['expires']<=now
            if expired or (b['state']=='READY' and (now-b['touched']>=self.idle or b['hold_day']!=day(now))):
                if not expired and jobs.active(db,b['id']) and b['hold_day']==day(now):
                    continue
                self.stop(db,b,expired)
                if not expired and self.auto_wake and b['hold_day']==day(now):
                    db.execute('INSERT INTO sleepers VALUES(?,?)',(b['id'],b['revision']+1))
                self.audit(db,'clock','expire' if expired else 'sleep',b['id'])
    def request(self,method,path,token,body=None,key='',match='',query=None):
        data={} if body is None else body
        need(type(data) is dict)
        need(token and token.isascii(),401,'AUTH')
        owner=secrets.compare_digest(token,self.owner)
        key_path=path=='/v1/keys' or path.startswith('/v1/keys/')
        with self.tx(shared=not owner and not key_path) as db:
            from . import owners
            hosted=owners.hosted(db)
            need(hosted or not getattr(self,'require_identity',False),503,'IDENTITY_UNAVAILABLE')
            binding=None
            now=int(self.clock())
            if owner:
                need(not hosted,403,'OWNER_MFA')
                actor,task,scopes='owner',None,[]
                if key_path:
                    owners.restrict_bootstrap(db,path,data)
                need(path in ('/v1/organizations','/v1/projects','/v1/tasks') or path=='/v1/keys' or path.startswith('/v1/keys/') or path.endswith('/preview'),403,'SCOPE')
            else:
                row=db.execute('SELECT * FROM credentials WHERE digest=? AND expires>?',(digest(token),now)).fetchone()
                need(row,401,'AUTH')
                if row['scopes']=='owner-mfa':
                    actor,binding=owners.authorize(db,row,method,path,data)
                    if hosted:
                        subject=owners.check_member(db,row['id'],binding['project'],['owner-mfa'])
                        actor='project-owner/'+digest(json.dumps([actor,subject]))
                    task,scopes=None,[]
                else:
                    need(not row['revoked'],401,'AUTH')
                    actor,task,scopes=row['id'],row['task'],row['scopes'].split()
                    need(not key_path and path not in ('/v1/organizations','/v1/projects','/v1/tasks'),403,'SCOPE')
                    self.lock_task(db,task)
                    now=int(self.clock())
                    need(row['expires']>now,401,'AUTH')
                    project=db.execute("SELECT project FROM tasks WHERE id=?",(task,)).fetchone()['project']
                    if hosted:
                        owners.check_member(db,actor,project,scopes)
                    elif owners.enrolled(db,project):
                        need(db.execute("""SELECT 1 FROM bindings b JOIN members m ON b.member=m.member
                            AND b.project=m.project WHERE b.credential=? AND b.project=? AND m.role='owner'""",
                            (actor,project)).fetchone(),403,'MEMBERSHIP')
            if task:
                self.reconcile(db,now,task)
            if method=='GET':
                return 200,self.read(db,path,task,scopes,query or {},actor=actor)
            need(0<len(key)<=128,400,'IDEMPOTENCY_REQUIRED')
            fp=digest(json.dumps([method,path,data,match],sort_keys=True))
            old=db.execute('SELECT * FROM requests WHERE actor=? AND request_key=?',(actor,key)).fetchone()
            if old:
                need(old['fingerprint']==fp,409,'CONFLICT')
                need(old['status']!=410,410,'GONE')
                result=json.loads(old['result'])
                if old['status']==201:
                    raise Problem(409,'KEY_ALREADY_ISSUED',key_id=result['id'])
                return old['status'],result
            if hosted and binding and method=='DELETE':
                need(db.execute('''SELECT 1 FROM bindings b JOIN credentials c ON b.credential=c.id
                    WHERE b.project=? AND b.member=? AND c.id=? AND c.revoked=0''',
                    (binding['project'],binding['member'],path.split('/')[-1])).fetchone(),
                    404,'NOT_FOUND')
            status,result=self.write(db,method,path,data,match,task,scopes,now,actor)
            if binding and status==201:
                db.execute('INSERT INTO bindings VALUES(?,?,?,?)',
                           (binding['project'],binding['member'],result['id'],'key/'+digest(actor+key)))
            stored={'id':result['id']} if status==201 else result
            db.execute('INSERT INTO requests VALUES(?,?,?,?,?)',(actor,key,fp,status,json.dumps(stored)))
            self.audit(db,actor,method+' '+path.split('/')[-1] if task else 'key-change',
                       (result or {}).get('id',path.split('/')[-1]))
            return status,result

    def read(self,db,path,task,scopes,q,actor=None):
        if path.endswith(('/files','/tree')):
            need('files' in scopes,403,'SCOPE')
        else:
            need('read' in scopes,403,'SCOPE')
        budget=self.budget(db,'task/'+task)
        if path=='/v1/system':
            row=db.execute('SELECT project,agent,org FROM tasks WHERE id=?',(task,)).fetchone()
            info=dict(row,mode='linux-fixture' if self.linux else self.mode,task=task,
                      scopes=sorted(scopes),**vars(self.limits))
            if info['mode']=='linux-dev':
                from .terminal import supported
                info['live_terminal']=supported(self,db)
            return info
        if path=='/v1/alerts':
            return dict(items=[dict(r) for r in db.execute(
                "SELECT id,happened,action FROM audit WHERE resource=? AND action LIKE ? ORDER BY happened,id",(task,'budget-%'))])
        if path=='/v1/balance':
            return dict(cap_u=budget['cap'],held_u=budget['held'],spent_u=budget['spent'],
                        available_u=budget['cap']-budget['spent']-budget['held'])
        if path=='/v1/sandboxes':
            return dict(items=[box_view(b) for b in db.execute('SELECT * FROM boxes WHERE task=? ORDER BY touched DESC',(task,))])
        if path=='/v1/tasks/'+task+'/receipt':
            by_box=self.grouped(db,'box IN (SELECT id FROM boxes WHERE task=?)',(task,))
            attempts=[]
            for b in db.execute('SELECT * FROM boxes WHERE task=? ORDER BY id',(task,)):
                need(b['state']=='TERMINATED',409,'RECEIPT_PENDING')
                attempts.append(dict(sandbox=b['id'],periods=by_box[b['id']]))
            need(attempts,404,'NOT_FOUND')
            net=sum(x['gross_u']-x['refund_u'] for a in attempts for x in a['periods'])
            version=db.execute('SELECT count(*) n FROM journal JOIN boxes ON boxes.id=journal.box WHERE task=?',(task,)).fetchone()['n']
            return dict(task=task,receipt_version=version,attempts=attempts,net_u=net,cap_u=budget['cap'],**self.prices)
        m=re.fullmatch('/v1/operations/([^/]+)(/events)?',path)
        if m:
            op=db.execute('SELECT * FROM operations WHERE id=?',(m[1],)).fetchone()
            need(op,404,'NOT_FOUND')
            box=self.getbox(db,op['box'],task)
            if not m[2]:
                job=db.execute('SELECT * FROM jobs WHERE id=?',(op['id'],)).fetchone()
                return outcome(op,job,box)
            need('run' in scopes and 'files' in scopes,403,'SCOPE')
            if op['action']=='terminal':
                need(db.execute('SELECT 1 FROM jobs WHERE id=? AND actor=?',(op['id'],actor)).fetchone(),403,'SCOPE')
            need(op['frames'],410,'GONE')
            cursor=int(q.get('after','0'))
            need(cursor>=0)
            return [x for x in json.loads(op['frames']) if x['seq']>cursor]
        m=re.fullmatch('/v1/sandboxes/([^/]+)(/usage|/files|/tree|/samples)?',path)
        need(m,404,'NOT_FOUND')
        b=self.getbox(db,m[1],task)
        if m[2]=='/tree':
            return dict(files=[dict(path=f['path'],bytes=len(f['content'].encode())) for f in
                db.execute('SELECT * FROM files WHERE box=? ORDER BY path',(m[1],))])
        if m[2]=='/samples':
            return dict(items=[dict(r) for r in db.execute(
                'SELECT s.* FROM samples s JOIN jobs j ON j.id=s.id WHERE j.box=? ORDER BY s.id',(m[1],))])
        if m[2]=='/usage':
            totals=self.periods(db,m[1])
            limit=self.budget(db,'box/'+m[1])
            return dict(cpu_us=sum(x['cpu_us'] for x in totals),ram_mib_us=sum(x['ram_mib_us'] for x in totals),
                        stored_mib_us=0,spent_u=limit['spent'],held_u=limit['held'],final=b['state']=='TERMINATED')
        if m[2]=='/files':
            f=db.execute('SELECT * FROM files WHERE box=? AND path=?',(m[1],q.get('path'))).fetchone()
            need(f,404,'NOT_FOUND')
            return dict(path=f['path'],text=f['content'])
        return box_view(b)

    def write(self,db,method,path,data,match,task,scopes,now,actor):
        if not task:
            if path in ('/v1/organizations','/v1/projects','/v1/tasks'):
                from .admin import create
                return create(self,db,method,path,data)
            rotation=re.fullmatch('/v1/keys/([a-f0-9]{32})/rotate',path)
            if rotation and method=='POST':
                need(not data)
                need(not db.execute('SELECT 1 FROM bindings WHERE credential=?',(rotation[1],)).fetchone(),409,'TEAM_KEY')
                old=db.execute('SELECT * FROM credentials WHERE id=? AND expires>? AND revoked=0',(rotation[1],now)).fetchone()
                need(old,404,'NOT_FOUND')
                kid,secret=uid(),secrets.token_urlsafe(32)
                db.execute('UPDATE credentials SET revoked=1 WHERE id=?',(rotation[1],))
                db.execute('INSERT INTO credentials VALUES(?,?,?,?,?,0)',(kid,digest(secret),old['task'],old['scopes'],old['expires']))
                self.audit(db,'owner','rotated',rotation[1])
                return 201,dict(id=kid,token=secret)
            if path=='/v1/keys' and method=='POST':
                validate(data,'IssueKey')
                need(db.execute('SELECT id FROM tasks WHERE id=? AND project=?',(data['task'],data['project'])).fetchone(),404,'NOT_FOUND')
                secret=secrets.token_urlsafe(32)
                kid=uid()
                db.execute('INSERT INTO credentials VALUES(?,?,?,?,?,0)',(kid,digest(secret),data['task'],' '.join(data['scopes']),now+data['ttl_s']))
                return 201,dict(id=kid,token=secret)
            if method=='DELETE' and re.fullmatch('/v1/keys/[^/]+',path):
                db.execute('UPDATE credentials SET revoked=1 WHERE id=?',(path.split('/')[-1],))
                return 204,None
            raise Problem(422,'PREVIEW_DISABLED')
        if re.fullmatch('/v1/operations/[0-9a-f]{32}/terminal',path) and method=='POST':
            from .terminal import send
            return send(self,db,path.split('/')[-2],data,task,scopes,actor)
        if re.fullmatch('/v1/operations/[^/]+/cancel',path) and method=='POST':
            need('stop' in scopes,403,'SCOPE')
            op=db.execute('SELECT * FROM operations WHERE id=?',(path.split('/')[-2],)).fetchone()
            need(op,404,'NOT_FOUND')
            self.getbox(db,op['box'],task)
            job=jobs.active(db,op['box'])
            if job and job['id']==op['id']:
                jobs.request_stop(self,db,job,'CANCELLED')
                return 202,outcome(op,db.execute('SELECT * FROM jobs WHERE id=?',(op['id'],)).fetchone(),None)
            raise Problem(409,'ALREADY_COMPLETE')
        m=re.fullmatch('/v1/sandboxes(?:/([^/]+)(?:/(files|pause|resume|commands|fork))?)?',path)
        need(m,404,'NOT_FOUND')
        bid=m[1]
        action=m[2] or ('terminate' if bid else 'create')
        need(method=={'terminate':'DELETE','files':'PUT'}.get(action,'POST'),405,'METHOD')
        scope={'files':'files','terminate':'stop','fork':'fork'}.get(action,'run')
        need(scope in scopes,403,'SCOPE')
        oid,frames=uid(),None
        if bid:
            b=self.getbox(db,bid,task)
            if action!='terminate':
                need(not jobs.active(db,bid),409,'BUSY')
                need(match=='"'+str(b['revision'])+'"',412,'REVISION')
                if (action=='commands' and self.auto_wake and b['state']=='PAUSED' and
                    db.execute('SELECT 1 FROM sleepers WHERE box=? AND revision=?',(bid,b['revision'])).fetchone()):
                    self.reserve(db,b,day(now))
                    db.execute('DELETE FROM sleepers WHERE box=?',(bid,))
                    db.execute("UPDATE boxes SET state='READY',revision=revision+1 WHERE id=?",(bid,))
                    self.audit(db,actor,'wake',bid)
                    b=self.getbox(db,bid,task)
                need(b['state']==('PAUSED' if action=='resume' else 'READY'),409,'STATE')
        if action in ('create','fork'):
            validate(data,'Create')
            need(data['task']==task,404,'NOT_FOUND')
            need(data['template']=='python-v1',422,'TEMPLATE')
            need(data['budget_u']<=self.budget(db,'task/'+task)['cap'],422,'BUDGET')
            parent,bid=bid,uid()
            db.execute("INSERT INTO boxes VALUES(?,?,'READY',1,?,?,?,NULL)",(bid,task,now+data['ttl_s'],now,parent))
            db.execute('INSERT INTO budgets(id,cap) VALUES(?,?)',('box/'+bid,data['budget_u']))
            self.reserve(db,self.getbox(db,bid,task),day(now))
            db.execute('INSERT INTO journal VALUES(?,?,?,0,0,0,?)',(uid(),bid,day(now),'start'))
            if parent:
                db.execute('INSERT INTO files SELECT ?,path,content FROM files WHERE box=?',(bid,parent))
        elif action=='files':
            validate(data,'File')
            name=data['path']
            need(len(name)<=240 and all(re.fullmatch('[A-Za-z0-9_.-]+',x) and x not in ('.','..') for x in name.split('/')),422,'PATH')
            need(len(data['text'].encode())<=65536,422,'SIZE')
            db.execute('INSERT INTO files VALUES(?,?,?) ON CONFLICT(box,path) DO UPDATE SET content=excluded.content',(bid,name,data['text']))
            need(db.execute('SELECT count(*) n FROM files WHERE box=?',(bid,)).fetchone()['n']<=64,422,'FILES')
        elif action=='commands':
            validate(data,'Exec')
            if data['argv'][0] in ('cat','python','python3'):
                need('files' in scopes,403,'SCOPE')
            if self.mode=='linux-dev':
                need('files' in scopes,403,'SCOPE')
                return jobs.enqueue(self,db,b,oid,data,now,actor)
            frames=json.dumps(simulate(db,bid,data['argv'],self.linux or self.mode=='linux-fixture',data['timeout_s']))
            self.settle(db,b,oid,day(now))
            self.renew(db,bid,now)
        elif action=='resume':
            db.execute('DELETE FROM sleepers WHERE box=?',(bid,))
            self.reserve(db,b,day(now))
            db.execute("UPDATE boxes SET state='READY',revision=revision+1 WHERE id=?",(bid,))
        elif b['state']!='TERMINATED':
            self.stop(db,b,action=='terminate')
        db.execute('UPDATE boxes SET touched=? WHERE id=?',(now,bid))
        db.execute('INSERT INTO operations VALUES(?,?,?,?)',(oid,bid,action,frames))
        return 202,outcome(dict(id=oid,box=bid,action=action),None,self.getbox(db,bid,task))

    def renew(self,db,bid,now):
        db.execute('SAVEPOINT renewal')
        try:
            self.reserve(db,db.execute('SELECT * FROM boxes WHERE id=?',(bid,)).fetchone(),day(now))
        except Problem as err:
            db.execute('ROLLBACK TO renewal')
            if err.status!=422:
                raise
            db.execute("UPDATE boxes SET state='PAUSED',revision=revision+1 WHERE id=?",(bid,))
        db.execute('RELEASE renewal')
