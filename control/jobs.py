"""Durable, single-cell dispatch. Only the trusted Linux development worker can claim."""
import json
import threading
from .store import Pg, day, need, uid, Problem, DEN

ACTIVE="state IN ('queued','running','launched','stopping','quarantine')"

def active(db,bid):
    return db.execute('SELECT * FROM jobs WHERE box=? AND '+ACTIVE,(bid,)).fetchone()

def append(db,oid,channel,text='',code=None):
    row=db.execute('SELECT frames FROM operations WHERE id=?',(oid,)).fetchone()
    frames=json.loads(row['frames'])
    need(code is not None or channel=='cancelled' or (len(frames)<512 and len(row['frames'])<500000),422,'OUTPUT_LIMIT')
    frames.append(dict(seq=len(frames)+1,channel=channel,data=text,exit_code=code))
    db.execute('UPDATE operations SET frames=? WHERE id=?',(json.dumps(frames),oid))

def fail(s,db,job,reason):
    oid=job['id']
    db.execute("UPDATE jobs SET state='failed',payload=NULL,reason=? WHERE id=?",(reason,oid))
    append(db,oid,'cancelled')
    s.audit(db,'controller',reason,oid)

def request_stop(s,db,job,reason):
    if job['state'] in ('queued','running'):
        # Running is claimed but the durable pre-spawn fence has not yet passed.
        fail(s,db,job,reason)
        return True
    if job['state']=='launched':
        db.execute("UPDATE jobs SET state='stopping',reason=? WHERE id=?",(reason,job['id']))
    return False

def quarantine(s,db,oid):
    changed=db.execute("""UPDATE jobs SET state='quarantine',reason='STOP_UNCONFIRMED'
                          WHERE id=? AND state IN ('launched','stopping')""",(oid,))
    if changed.rowcount:
        s.audit(db,'controller','quarantine',oid)

def reconcile(s,db,now,task=None):
    if not task and isinstance(db,Pg) and db.execute(
            "SELECT to_regnamespace('dispatch') IS NOT NULL AS scoped").fetchone()['scoped']:
        db.execute("SELECT dispatch.prune()")
    clause=' AND box IN (SELECT id FROM boxes WHERE task=?)' if task else ''
    params=(task,) if task else ()
    for j in db.execute('SELECT * FROM jobs WHERE '+ACTIVE+' AND deadline<=?'+clause,(now,*params)).fetchall():
        if j['state']=='quarantine':
            continue
        if not request_stop(s,db,j,'LEASE_EXPIRED'):
            quarantine(s,db,j['id'])
    db.execute("""UPDATE operations SET frames=NULL WHERE frames IS NOT NULL AND id IN
        (SELECT id FROM jobs WHERE deadline<? AND state IN ('succeeded','failed')"""+clause+')',(now-s.limits.retention,*params))

def enqueue(s,db,b,oid,data,now,actor):
    need(b['expires']>now+1 and b['hold_day']==day(now),409,'WINDOW')
    if isinstance(db,Pg):
        db.execute("SELECT pg_advisory_xact_lock(303,1)")
    need(day(now+s.limits.seconds+2)==day(now),409,'ROLLOVER')
    need(not active(db,b['id']),409,'BUSY')
    need(db.execute('SELECT count(*) n FROM jobs WHERE '+ACTIVE).fetchone()['n']<s.limits.slots,429,'QUEUE_FULL')
    need(db.execute('SELECT count(*) n FROM jobs WHERE box=?',(b['id'],)).fetchone()['n']<256,422,'JOB_LIMIT')
    db.execute("INSERT INTO operations VALUES(?,?,?,?)",(oid,b['id'],'commands','[]'))
    db.execute("INSERT INTO jobs VALUES(?,?,?,?,'queued',NULL,?,NULL)",
               (oid,b['id'],actor,json.dumps(data),min(now+s.limits.queue_seconds,b['expires'])))
    if data['argv']==['pty-demo','live']:
        from .terminal import open_session
        open_session(s,db,oid,data['argv'])
    db.execute('UPDATE boxes SET touched=? WHERE id=?',(now,b['id']))
    return 202,dict(id=oid,resource=b['id'],status='pending',error=None)

def valid(db,job,now):
    return (job and job['deadline']>now and db.execute(
        'SELECT id FROM credentials WHERE id=? AND revoked=0 AND expires>?',(job['actor'],now)).fetchone())

def claim(s):
    need(s.mode=='linux-dev',403,'WRONG_BACKEND')
    if hasattr(s,'dispatcher'):
        return s.dispatcher.claim(s)
    with s.tx(shared=True) as db:
        if isinstance(db,Pg):
            need(not db.execute("SELECT to_regnamespace('dispatch') IS NOT NULL AS scoped").fetchone()['scoped'],
                 403,'WORKER_BINDING')
        candidates=db.execute("""SELECT j.id,b.task FROM jobs j JOIN boxes b ON b.id=j.box
            WHERE j.state='queued' ORDER BY j.deadline,j.id LIMIT 24""").fetchall()
        for candidate in candidates:
            if not s.lock_task(db,candidate['task'],attempt=True):
                continue
            now=int(s.clock())
            s.reconcile(db,now,candidate['task'])
            j=db.execute("SELECT * FROM jobs WHERE id=? AND state='queued'",(candidate['id'],)).fetchone()
            if not j:
                return
            break
        else:
            return
        b=db.execute('SELECT * FROM boxes WHERE id=?',(j['box'],)).fetchone()
        if not valid(db,j,now) or b['state']!='READY' or b['hold_day']!=day(now) or day(now+s.limits.seconds+2)!=day(now):
            fail(s,db,j,'GRANT_DENIED')
            return
        data=json.loads(j['payload'])
        timeout=min(s.limits.seconds,data['timeout_s'],b['expires']-now-1)
        if getattr(s,'renewable_grants',False):
            timeout=min(timeout,s.grant_deadline(db,b,j['actor'],now)-now-3)
        if timeout<=0:
            fail(s,db,j,'EXPIRED')
            return
        lease=uid()
        db.execute("UPDATE jobs SET state='running',lease=?,deadline=?,payload=NULL WHERE id=?",
                   (lease,now+timeout+3,j['id']))
        files={r['path']:r['content'] for r in db.execute('SELECT * FROM files WHERE box=?',(j['box'],))}
        return j['id'],lease,data['argv'],files,timeout

def execute(s, *, claimed=None, runner=None):
    from runner.worker import run
    run=runner or run
    args=claim(s) if claimed is None else claimed
    if not args:
        return False
    oid,lease,argv,files,timeout=args
    def bound(db):
        if hasattr(s,'dispatcher'):
            return s.dispatcher.duration(db,oid,lease)==timeout
        return not isinstance(db,Pg) or not db.execute(
            "SELECT to_regnamespace('dispatch') IS NOT NULL AS scoped").fetchone()['scoped']
    def current(db):
        if not bound(db):
            return None
        return db.execute("SELECT * FROM jobs WHERE state='launched' AND id=? AND lease=?",(oid,lease)).fetchone()
    def cancelled():
        with s.job_tx(oid) as db:
            return not valid(db,current(db),int(s.clock()))
    def emit(channel,text):
        with s.job_tx(oid) as db:
            need(valid(db,current(db),int(s.clock())),409,'FENCED')
            append(db,oid,channel,text)
    launched=False
    measured=False
    try:
        with s.job_tx(oid) as db:
            grant=db.execute("SELECT * FROM jobs WHERE state='running' AND id=? AND lease=?",(oid,lease)).fetchone()
            need(valid(db,grant,int(s.clock())) and bound(db),409,'FENCED')
            db.execute("UPDATE jobs SET state='launched' WHERE id=?",(oid,))
        launched=True
        options={}
        if argv==['pty-demo','live']:
            from .terminal import driver
            need(runner is None,409,'TERMINAL_RUNNER')
            options['terminal_driver']=driver(s,oid,lease)
        if getattr(s,'renewable_grants',False):
            def authorize():
                with s.job_tx(oid) as db:
                    j=current(db)
                    now=s.clock()
                    need(valid(db,j,int(now)),409,'FENCED')
                    b=db.execute('SELECT * FROM boxes WHERE id=?',(j['box'],)).fetchone()
                    end=min(j['deadline'],s.grant_deadline(db,b,j['actor'],int(now)))
                    # Leave room for GNU timeout, its kill grace and startup.
                    need(b['state']=='READY' and end-s.clock()>=timeout+0.5,409,'WINDOW')
            authorize()
            if runner is None:
                options['before_launch']=authorize
        stats=run(argv,files,timeout,emit,cancelled=cancelled,**options)
        if hasattr(s,'record_completion'):
            measured=True
            s.record_completion(oid,lease,stats,sum(len(t.encode()) for t in files.values()))
            s.post_completion(oid)
            return True
        with s.job_tx(oid) as db:
            j=current(db)
            now=int(s.clock())
            need(valid(db,j,now),409,'FENCED')
            b=db.execute('SELECT * FROM boxes WHERE id=?',(j['box'],)).fetchone()
            need(b['state']=='READY' and b['expires']>now and b['hold_day']==day(now),409,'EXPIRED')
            cpu,wall,peak=(stats[k] for k in ('cpu_us','wall_us','peak_kib'))
            need(all(type(n) is int and 0<=n<=10**9 for n in (cpu,wall,peak)) and wall and peak,503,'METER')
            ram=((peak+1023)//1024)*wall
            storage=sum(len(t.encode()) for t in files.values())
            need((s.units(cpu,ram)+DEN-1)//DEN<=s.hold,503,'GRANT_EXCEEDED')
            db.execute('INSERT INTO samples VALUES(?,?,?,?,?,?)',(oid,cpu,wall,peak,storage,stats['exit_code']))
            s.settle(db,b,oid,day(now),cpu,ram,'linux-dev')
            s.renew(db,b['id'],now)
            db.execute('UPDATE boxes SET touched=? WHERE id=?',(now,b['id']))
            db.execute("UPDATE jobs SET state='succeeded' WHERE id=?",(oid,))
            append(db,oid,'timeout' if stats['exit_code']==124 else 'exit','',stats['exit_code'])
            s.audit(db,'worker','settle',oid)
            if getattr(s, 'renewable_grants', False):
                need(valid(db, j, int(s.clock())), 409, 'FENCED')
        return True
    except Exception as error:
        # A losing duplicate cannot fail the winning dispatch. If commit itself
        # was ambiguous, the sweeper distinguishes pre- from post-launch.
        if not launched:
            return True
        with s.job_tx(oid) as db:
            j=db.execute('SELECT * FROM jobs WHERE id=? AND lease=? AND '+ACTIVE,(oid,lease)).fetchone()
            # A delayed worker cannot attest its own disappearance after lease loss.
            if not j or j['state']=='quarantine' or not bound(db):
                return True
            if measured and j['state'] in ('launched','stopping'):
                db.execute("UPDATE jobs SET state='quarantine',reason='MEASUREMENT_UNCONFIRMED' WHERE id=?",(oid,))
                s.audit(db,'controller','measurement-unconfirmed',oid)
                return True
            if j and j['state'] in ('launched','stopping') and j['deadline']<=int(s.clock()):
                quarantine(s,db,oid)
                return True
            if j:
                fail(s,db,j,j['reason'] or (error.body['code'] if isinstance(error,Problem) else
                     'INVALID_WORKLOAD' if isinstance(error,ValueError) else 'WORKER_FAILURE'))
                b=db.execute('SELECT * FROM boxes WHERE id=?',(j['box'],)).fetchone()
                if b['state']=='STOPPING':
                    s.stop(db,b,True)
        return True

class Worker(threading.Thread):
    def __init__(self,service):
        super().__init__()
        self.service=service
        self.done=threading.Event()

    def run(self):
        while not self.done.is_set():
            try:
                if execute(self.service):
                    continue
            except Exception:
                self.done.wait(1)
            self.done.wait(.08)
