"""One local SQLite writer, one private user scope per trusted VM. No external ingress."""
import errno
import fcntl
import json
import os
from pathlib import Path
import re
import select
import subprocess
import threading
import time
from .service import Service,operation
from .store import DEFAULT,DEN,Problem,day,need,uid,validate
from . import jobs, incidents
from lab import guardian
from runtime.upstream_memory import fork_fits

ROOT=Path(__file__).resolve().parents[1]
CG=Path('/sys/fs/cgroup')
BOOT=Path('/proc/sys/kernel/random/boot_id')
MODE='firecracker-dev'
HOLD=600
MAX_COMMANDS=256
SCHEMA="""
CREATE TABLE IF NOT EXISTS vm_sessions(box text PRIMARY KEY REFERENCES boxes,owner text REFERENCES credentials,
 epoch text UNIQUE NOT NULL,boot text NOT NULL,scope text,sequence integer DEFAULT 0 NOT NULL);
CREATE TABLE IF NOT EXISTS vm_guardians(box text PRIMARY KEY REFERENCES vm_sessions,secret blob NOT NULL);
CREATE TABLE IF NOT EXISTS vm_samples(box text REFERENCES boxes,n integer,action text,cpu bigint,elapsed bigint,
 ram bigint,storage bigint,size bigint,peak bigint,pids integer,PRIMARY KEY(box,n));
""" + incidents.SCHEMA

def local_group(pid):
    value=Path(f'/proc/{pid}/cgroup').read_text().strip()
    pattern=rf'0::(/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/app.slice/run-p{pid}-i[0-9]+\.scope)(?:/supervisor)?'
    match=re.fullmatch(pattern,value)
    return match[1] if match else None

def gone(boot,group):
    if boot!=BOOT.read_text().strip() or not group:
        return True
    need((CG/'cgroup.controllers').is_file() and re.fullmatch(r'/user\.slice/user-\d+\.slice/user@\d+\.service/app\.slice/run-p\d+-i\d+\.scope',group),503,'SCOPE_UNVERIFIED')
    directory=CG/group.lstrip('/')
    # systemd can retire the scope between open and read. kernfs then
    # reports ENODEV even after a clean guardian exit. Require a new
    # positive observation, never accept a read failure as proof.
    for _ in range(3):
        try:
            return 'populated 0' in (directory/'cgroup.events').read_text().splitlines()
        except OSError as error:
            if error.errno not in (errno.ENOENT, errno.ENODEV, errno.ENXIO):
                raise
            try:
                directory.stat()
            except FileNotFoundError:
                return True
    return False

class Channel:
    def __init__(self,assets,*,announce=False):
        if isinstance(assets,subprocess.Popen):
            self.process=assets
            return
        env={k:os.environ[k] for k in ('HOME','XDG_RUNTIME_DIR','DBUS_SESSION_BUS_ADDRESS') if k in os.environ}
        env.update(PATH='/usr/bin:/bin',LANG='C.UTF-8')
        if isinstance(assets, Path):
            arguments, descriptors = [str(assets)], ()
        else:
            descriptors = tuple(assets.fds)
            arguments = ['--pre-stage' if announce else '--sealed', assets.initrd_sha256, *map(str, descriptors)]
        self.process=subprocess.Popen(['/usr/bin/python3','-B','-m','lab.guardian',*arguments],env=env,cwd=ROOT,pass_fds=descriptors,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)

        try:
            p=self.process
            need(select.select([p.stdout],[],[],5)[0],503,'NO_GUARDIAN')
            p.cell_pid=json.loads(p.stdout.readline(64))['pid']
            need(type(p.cell_pid) is int and p.cell_pid>1,503,'NO_GUARDIAN')
        except BaseException:
            self.close()
            raise

    def claim(self,*identity):
        p=self.process
        frame=guardian.binding(*identity)
        need(p.stdin.write(frame)==len(frame) and select.select([p.stdout],[],[],5)[0]
             and p.stdout.readline(64)==b'{"bound":true}\n',503,'NO_GUARDIAN')

    def bind(self):
        start=time.monotonic()
        while time.monotonic()-start<5 and self.process.poll() is None:
            group=local_group(self.process.cell_pid)
            if group:
                return group
            time.sleep(.01)
        raise RuntimeError('missing delegated scope')

    def call(self,action,data=None,timeout=15):
        p=self.process
        raw=json.dumps(dict(action=action,data=data)).encode()+b'\n'
        need(len(raw)<4096 and p.stdin.write(raw)==len(raw),503,'SEND')
        need(select.select([p.stdout],[],[],timeout)[0],503,'CELL_TIMEOUT')
        reply=json.loads(p.stdout.readline(8193))
        need(reply.get('ok') is True,503,'VM_FAILURE')
        if action=='stop':
            need(p.wait(timeout=3)==0 and reply['pids']==0,503,'NOT_FENCED')
        return reply

    def close(self):
        p=self.process
        p.stdin.close()
        try:
            p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=3)
        finally:
            p.stdout.close()

def latest(db,bid):
    return db.execute('SELECT * FROM vm_samples WHERE box=? ORDER BY n DESC LIMIT 1',(bid,)).fetchone()

def charge(s,row):
    return s.units(row['cpu'],row['ram'])+row['storage']*s.prices['stored_u_per_gib_hour']

def record(s,db,bid,action,r):
    prev=latest(db,bid)
    cpu,elapsed,size,peak,pids=[r[k] for k in ('cpu_us','elapsed_us','snapshot_bytes','peak_bytes','pids')]
    need(all(type(x) is int and x>=0 for x in (cpu,elapsed,size,peak,pids)),503,'METER')
    need(cpu<=65000000 and elapsed<=60000000 and size<=300*1024**2 and peak<=1024**3 and pids<=64,503,'METER')
    if prev:
        need(cpu>=prev['cpu'] and elapsed>prev['elapsed'],503,'REGRESSION')
        interval=elapsed-prev['elapsed']
        need(interval<=15000000,503,'GAP')
        ram=prev['ram']+(256*interval if prev['pids'] or action=='restart' else 0)
        storage=prev['storage']+((prev['size']+1048575)//1048576)*interval
    else:
        need(action=='boot' and pids>0,503,'NO_BASELINE')
        ram,storage=256*elapsed,0
    n=prev['n']+1 if prev else 1
    db.execute('INSERT INTO vm_samples VALUES(?,?,?,?,?,?,?,?,?,?)',(bid,n,action,cpu,elapsed,ram,storage,size,peak,pids))
    row=latest(db,bid)
    need(charge(s,row)<=s.hold*DEN,503,'GRANT_EXCEEDED')
    return row

class MicroVM(Service):
    vm_backend=True

    @property
    def guest_tty(self):
        return type(self) is MicroVM

    def __init__(self,path,*args,assets,**kwargs):
        need(str(path).startswith(('postgres:','postgresql:','file:')) is False and str(path)!=':memory:',400,'LOCAL_SQLITE')
        need(kwargs.get('mode')==MODE and kwargs.get('bootstrap',True) and not os.geteuid()==0,400,'PROFILE')
        self.assets=Path(assets).resolve(strict=True)
        self.receipts=Path(str(Path(path).resolve())+'.fences')
        self.receipts.mkdir(mode=0o700,exist_ok=True)
        guardian._directory(self.receipts)
        self.shutdown=threading.Event()
        self.threads={}
        self.checkpoints={}
        self.guard=threading.Lock()
        self.staged=None
        self.owner_fd=os.open(Path(path).resolve(),os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(self.owner_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            super().__init__(path,*args,**kwargs)
            need(self.prices==DEFAULT and self.limits.workers<=2,400,'VM_POLICY')
            self.hold=HOLD
            with self.tx() as db:
                for stmt in SCHEMA.split(';'):
                    if stmt.strip():
                        db.execute(stmt)
                for action in ('DELETE','UPDATE'):
                    db.execute(f"CREATE TRIGGER IF NOT EXISTS locked_vm_{action} BEFORE {action} ON vm_samples BEGIN SELECT RAISE(ABORT,'immutable'); END")
                self.initialize_profile(db)
                # Earlier cells retained completed transcripts until the time limit.
                db.execute("""UPDATE operations SET frames=NULL WHERE action='terminal'
                    AND frames IS NOT NULL AND box IN (SELECT id FROM boxes WHERE state='TERMINATED')""")
                for b in db.execute("SELECT * FROM boxes WHERE state!='TERMINATED'").fetchall():
                    self.recover(db,b)
            from lab.cell import Template
            self.template=Template(self.assets)
        except BaseException:
            os.close(self.owner_fd)
            raise

    def close(self):
        self.shutdown.set()
        with self.guard:
            self.discard_staged()
            active=list(self.threads.values())
        for thread in active:
            thread.join()
        self.template.close()
        os.close(self.owner_fd)

    def lock_task(self,db,task,attempt=False):
        result=super().lock_task(db,task,attempt)
        need(not incidents.blocked(db,task),403,'SUSPENDED')
        return result

    def initialize_profile(self,db):
        pass

    def idle_due(self,db,b,now):
        return now-b['touched']>=self.idle

    def suspend(self,channel,bid,payload,timeout):
        return channel.call('pause',None,timeout)

    def paused(self,db,b,reply):
        self.checkpoints[b['id']]=reply['checkpoint']

    def discard_staged(self):
        # Caller holds guard. No VM can exist until worker commits the binding.
        if self.staged:
            channel, _, timer = self.staged
            self.staged = None
            timer.cancel()
            channel.close()

    def pre_stage(self):
        """Operator-only, one empty sidecar. No pre-boot, identity or guest bytes."""
        with self.guard:
            need(not self.shutdown.is_set() and self.staged is None and
                 len(self.threads)<self.limits.workers,409,'STAGE_BUSY')
            deadline = time.monotonic()+3
            channel = Channel(self.template, announce=True)
            try:
                output = channel.process.stdout
                need(select.select([output],[],[],3)[0] and
                     output.readline(64)==b'{"prepared":true}\n',503,'STAGE_FAILED')
                def expire():
                    with self.guard:
                        if self.staged and self.staged[0] is channel:
                            self.discard_staged()
                remaining = deadline-time.monotonic()
                need(remaining>0 and not self.shutdown.is_set(),503,'STAGE_EXPIRED')
                timer = threading.Timer(remaining,expire)
                self.staged = channel, deadline, timer
                timer.start()
            except BaseException:
                self.staged = None
                channel.close()
                raise

    def next_channel(self):
        with self.guard:
            if self.staged:
                channel, deadline, timer = self.staged
                if time.monotonic()<deadline and channel.process.poll() is None:
                    self.staged = None
                    timer.cancel()
                    return Channel(channel.process)
                self.discard_staged()
        return Channel(self.template)

    def grouped(self,db,clause,args):
        result=super().grouped(db,clause,args)
        for bid,periods in result.items():
            sample=latest(db,bid)
            if sample and sample['action']=='stop':
                for p in periods:
                    if p['cpu_us']==sample['cpu'] and p['ram_mib_us']==sample['ram']:
                        p['stored_mib_us']=sample['storage']
                        gross,p['residual']=divmod(charge(self,sample),DEN)
                        p['refund_u']+=gross-p['gross_u']
                        p['gross_u']=gross
        return result

    def read(self,db,path,task,scopes,q,actor=None):
        result=super().read(db,path,task,scopes,q,actor=actor)
        if path=='/v1/system':
            result.update(template='summary-v1',minimum_u=self.hold,max_lifetime_s=45,live_terminal=self.guest_tty)
        if path.endswith(('/usage','/samples')):
            bid=path.split('/')[3]
            row=latest(db,bid)
            if path.endswith('/samples'):
                return dict(items=[dict(id=str(x['n']),cpu_us=x['cpu'],wall_us=x['elapsed'],
                    peak_kib=x['peak']//1024,stored_bytes=x['size'],phase=x['action'],pids=x['pids'])
                    for x in db.execute('SELECT * FROM vm_samples WHERE box=? ORDER BY n',(bid,))])
            if row:
                result.update(cpu_us=row['cpu'],ram_mib_us=row['ram'],stored_mib_us=row['storage'],
                              measured_u=charge(self,row)//DEN)
        return result

    def request(self,*args,**kwargs):
        need(not self.shutdown.is_set(),503,'DRAIN')
        status,result=super().request(*args,**kwargs)
        if status==202 and result['status']=='pending':
            self.dispatch(result['resource'])
        return status,result

    def dispatch(self,bid):
        with self.guard:
            if self.shutdown.is_set() or bid in self.threads:
                return
            with self.tx() as db:
                if not db.execute("SELECT 1 FROM boxes WHERE id=? AND state='STARTING'",(bid,)).fetchone():
                    return
            thread=threading.Thread(target=self.worker,args=(bid,))
            self.threads[bid]=thread
            thread.start()

    def reconcile(self,db,now,task=None):
        # The owning thread orders all VMM effects. Never free holds from a timer.
        db.execute("""UPDATE operations SET frames=NULL WHERE frames IS NOT NULL AND id IN
          (SELECT id FROM jobs WHERE state IN ('succeeded','failed') AND deadline<?)""",(now-self.limits.retention,))

    def sweep(self):
        with self.guard:
            with self.tx() as db:
                for b in db.execute("SELECT * FROM boxes WHERE state!='TERMINATED'").fetchall():
                    if b['id'] not in self.threads and (b['state']!='STARTING' or b['touched']+15<int(self.clock())):
                        self.recover(db,b)
                self.reconcile(db,int(self.clock()))

    def fenced(self,db,v):
        if not v['scope']:
            return False
        row=db.execute("SELECT secret FROM vm_guardians WHERE box=?",(v['box'],)).fetchone()
        return bool(row and gone(v['boot'],v['scope']) and guardian.verify(
            self.receipts,row['secret'],v['epoch'],v['boot'],v['scope']))

    def recover(self,db,b):
        bid=b['id']
        v=db.execute('SELECT * FROM vm_sessions WHERE box=?',(bid,)).fetchone()
        need(v,503,'UNKNOWN_SESSION')
        # The scope is committed before boot. A missing binding is safe only
        # before the first dispatch, never for a previously measured launch.
        if not v['scope']:
            need(b['state']=='STARTING' and not latest(db,bid) and not db.execute(
                "SELECT 1 FROM jobs WHERE box=? AND lease IS NOT NULL",(bid,)).fetchone(),
                503,'SCOPE_UNVERIFIED')
        elif not self.fenced(db,v):
            if b['state']!='QUARANTINE':
                db.execute("UPDATE boxes SET state='QUARANTINE' WHERE id=?",(bid,))
                self.audit(db,'controller','await-fence',bid)
            return
        j=jobs.active(db,bid)
        if j:
            forking=b['parent'] and db.execute("SELECT 1 FROM operations WHERE id=? AND action='create'",
                                              (j['id'],)).fetchone()
            jobs.fail(self,db,j,(j['reason'] if forking else None) or 'VM_INTERRUPTED')
        self.release(db,b)
        self.seal(db,bid)
        self.audit(db,'controller','fenced-waiver',bid)

    def seal(self,db,bid):
        self.checkpoints.pop(bid,None)
        db.execute("UPDATE operations SET frames=NULL WHERE box=? AND action='terminal'",(bid,))
        db.execute('DELETE FROM sleepers WHERE box=?',(bid,))
        db.execute('DELETE FROM files WHERE box=?',(bid,))
        db.execute("UPDATE boxes SET state='TERMINATED',revision=revision+1,hold_day=NULL WHERE id=?",(bid,))

    def write(self,db,method,path,data,match,task,scopes,now,actor):
        if not task:
            return super().write(db,method,path,data,match,task,scopes,now,actor)
        fork=re.fullmatch(r'/v1/sandboxes/([0-9a-f]{32})/fork',path)
        if fork:
            need(method=='POST',405,'METHOD')
            need({'fork','run','files'}<=set(scopes),403,'SCOPE')
            parent=self.getbox(db,fork[1],task)
            need(parent['state']=='PAUSED' and parent['expires']>now and fork[1] in self.checkpoints,409,'CHECKPOINT')
            need(not jobs.active(db,fork[1]),409,'BUSY')
            need(fork_fits(1,self.limits.workers),429,'HOST_FULL')
            need(match=='"'+str(parent['revision'])+'"',412,'REVISION')
            need(db.execute("""SELECT 1 FROM vm_sessions v JOIN credentials c ON c.id=v.owner
                    WHERE v.box=? AND c.expires>? AND c.revoked=0""",(fork[1],now)).fetchone(),409,'EXPIRED')
        if re.fullmatch(r'/v1/operations/[0-9a-f]{32}/terminal',path):
            return super().write(db,method,path,data,match,task,scopes,now,actor)
        if path.endswith('/cancel'):
            need('stop' in scopes and method=='POST',403,'SCOPE')
            op=db.execute('SELECT * FROM operations WHERE id=?',(path.split('/')[-2],)).fetchone()
            need(op,404,'NOT_FOUND')
            target=self.getbox(db,op['box'],task)
            restoring=(op['action']=='create' and target['parent'] and target['state']=='STARTING')
            need(restoring or op['action'] in ('commands','terminal'),409,'STATE')
            job=jobs.active(db,op['box'])
            need(job and job['id']==op['id'],409,'ALREADY_COMPLETE')
            if op['action']=='terminal' and job['state']=='queued':
                jobs.fail(self,db,job,'CANCELLED')
                return 202,dict(operation(op),status='failed',error='CANCELLED')
            db.execute("UPDATE jobs SET state='stopping',reason='CANCELLED' WHERE id=?",(job['id'],))
            return 202,dict(operation(op),status='pending')
        live=False
        if path=='/v1/sandboxes' or fork:
            occupied=db.execute("SELECT count(*) n FROM boxes WHERE state!='TERMINATED'").fetchone()['n']
            # An extra parked parent may sponsor its second sibling. Keep the
            # two-running-guest ceiling. Never lend the slot to another task.
            if occupied >= self.limits.workers:
                need(fork and type(self) is MicroVM and occupied==self.limits.workers==2
                     and self.limits.slots>=3 and db.execute(
                         "SELECT 1 FROM boxes WHERE parent=? AND state IN ('READY','STARTING')",
                         (fork[1],)).fetchone(),429,'HOST_FULL')
                from runtime.upstream_memory import can_place
                need(can_place(2048),429,'HOST_FULL')
            need(day(now)==day(now+65),409,'ROLLOVER')
            if data.get('template')=='summary-v1':
                data=dict(data,template='python-v1')
            _,op=super().write(db,method,'/v1/sandboxes',data,match,task,scopes,now,actor)
            bid,oid=op['resource'],op['id']
            deadline=now+min(45,data['ttl_s'])
            db.execute("UPDATE boxes SET state='STARTING',expires=? WHERE id=?",(deadline,bid))
            db.execute('INSERT INTO vm_sessions(box,owner,epoch,boot) VALUES(?,?,?,?)',
                       (bid,actor,uid(),BOOT.read_text().strip()))
            if fork:
                db.execute("UPDATE boxes SET parent=? WHERE id=?",(fork[1],bid))
                db.execute("UPDATE vm_sessions SET sequence=(SELECT sequence FROM vm_sessions WHERE box=?) WHERE box=?",(fork[1],bid))
                db.execute("INSERT INTO files SELECT ?,path,content FROM files WHERE box=?",(bid,fork[1]))
                self.audit(db,actor,'fork',bid)
            db.execute("UPDATE operations SET frames='[]' WHERE id=?",(oid,))
        else:
            m=re.fullmatch(r'/v1/sandboxes/([^/]+)(?:/(files|commands|pause|resume))?',path)
            need(m,404,'NOT_FOUND')
            bid,action=m[1],m[2] or 'terminate'
            b=self.getbox(db,bid,task)
            if action=='files':
                return super().write(db,method,path,data,match,task,scopes,now,actor)
            need(method==('DELETE' if action=='terminate' else 'POST'),405,'METHOD')
            need(('stop' if action=='terminate' else 'run') in scopes,403,'SCOPE')
            if action=='terminate' and b['state']=='TERMINATED':
                return super().write(db,method,path,data,match,task,scopes,now,actor)
            need(not jobs.active(db,bid),409,'BUSY')
            need(b['state'] in ('READY','PAUSED'),409,'STATE')
            waking=(action=='commands' and b['state']=='PAUSED' and self.auto_wake and
                    db.execute("SELECT 1 FROM sleepers WHERE box=? AND revision=?",(bid,b['revision'])).fetchone())
            need(not db.execute("SELECT 1 FROM boxes WHERE parent=? AND state='STARTING'",(bid,)).fetchone(),409,'FORK_BUSY')
            if action!='terminate':
                if (action=='resume' or waking) and type(self) is MicroVM:
                    # Count queued wake requests too, under the same write lock.
                    busy=sum(r['state']!='PAUSED' or bool(jobs.active(db,r['id']))
                             for r in db.execute("SELECT id,state FROM boxes WHERE state!='TERMINATED'"))
                    need(busy<self.limits.workers,429,'HOST_FULL')
                need(match=='"'+str(b['revision'])+'"',412,'REVISION')
                need(b['state']==('PAUSED' if action=='resume' or waking else 'READY'),409,'STATE')
            if action=='commands':
                need(db.execute("SELECT count(*) n FROM operations WHERE box=? AND action IN ('commands','terminal')",
                                (bid,)).fetchone()['n']<MAX_COMMANDS,422,'JOB_LIMIT')
                validate(data,'Exec')
                need('files' in scopes,403,'SCOPE')
                argv=data['argv']
                live=argv==['pty-demo','live']
                need(argv in (['json-summary','data.json'],['last-result']) or
                     (live and self.guest_tty and not waking),422,'UNSUPPORTED_COMMAND')
                values=None
                if argv[0]=='json-summary':
                    f=db.execute("SELECT content FROM files WHERE box=? AND path='data.json'",(bid,)).fetchone()
                    need(f,404,'NOT_FOUND')
                    try:
                        values=json.loads(f['content'])
                    except (ValueError,RecursionError):
                        raise Problem(422,'DATA')
                    need(type(values) is list and 1<=len(values)<=256 and all(type(x) is int and abs(x)<=1000000 for x in values),422,'DATA')
                elif not live:
                    need(db.execute('SELECT sequence FROM vm_sessions WHERE box=?',(bid,)).fetchone()['sequence']>0,409,'NO_RESULT')
                data=dict(values=values,timeout=min(data['timeout_s'],self.limits.seconds))
            else:
                need(not data)
            oid=uid()
            deadline=b['expires']
            db.execute("INSERT INTO operations VALUES(?,?,?,'[]')",(oid,bid,action))
        db.execute("INSERT INTO jobs VALUES(?,?,?,?,'queued',NULL,?,NULL)",(oid,bid,actor,json.dumps(data),deadline))
        if live:
            from .terminal import open_session
            open_session(self,db,oid,argv)
        return 202,dict(id=oid,resource=bid,status='pending',error=None)

    def worker(self,bid):
        channel=None
        try:
            channel=self.next_channel()
            group=channel.bind()
            secret=os.urandom(32)
            with self.tx() as db:
                v=db.execute("SELECT * FROM vm_sessions WHERE box=?",(bid,)).fetchone()
                need(db.execute("SELECT state FROM boxes WHERE id=?",(bid,)).fetchone()['state']=='STARTING',
                     409,'STALE_LAUNCH')
            channel.claim(self.receipts,secret,v['epoch'],v['boot'],group)
            with self.tx() as db:
                need(db.execute("SELECT state FROM boxes WHERE id=?",(bid,)).fetchone()['state']=='STARTING',
                     409,'STALE_LAUNCH')
                db.execute("INSERT INTO vm_guardians VALUES(?,?)",(bid,secret))
                need(db.execute("UPDATE vm_sessions SET scope=? WHERE box=? AND scope IS NULL",(group,bid)).rowcount==1,409,'ALREADY_CLAIMED')
                self.audit(db,'supervisor','claim',bid)
            self.drive(bid,channel)
        except Exception:
            # Never replay an uncertain launch. Reconcile after cgroup fencing.
            pass
        finally:
            try:
                if channel:
                    channel.close()
                with self.tx() as db:
                    b=db.execute('SELECT * FROM boxes WHERE id=?',(bid,)).fetchone()
                    if b['state']!='TERMINATED':
                        self.recover(db,b)
            finally:
                with self.guard:
                    self.threads.pop(bid,None)

    def drive(self,bid,channel):
        deadline=time.monotonic()+45
        pulse=0
        while True:
            action='sample'
            payload={}
            with self.tx() as db:
                now=int(self.clock())
                b=db.execute("SELECT * FROM boxes WHERE id=?",(bid,)).fetchone()
                j=jobs.active(db,bid)
                allowed=db.execute("""SELECT 1 FROM vm_sessions v JOIN credentials c ON c.id=v.owner
                            WHERE v.box=? AND c.revoked=0 AND c.expires>?""",(bid,now)).fetchone()
                if (not allowed or incidents.blocked(db,b['task']) or self.shutdown.is_set() or b['expires']<=now or
                        b['hold_day']!=day(now) or time.monotonic()>=deadline or
                        (j and (j['state']=='stopping' or not jobs.valid(db,j,now)))):
                    if j and b['parent'] and b['state']=='STARTING':
                        # Unbooted guest. Close the channel and await the guardian before resolving.
                        return
                    if j:
                        jobs.fail(self,db,j,j['reason'] or 'STOPPED')
                    action='stop'
                    j=None
                elif not j and self.auto_wake and b['state']=='READY' and self.idle_due(db,b,now):
                    # Reserve a durable operation before releasing the DB lock.
                    oid=uid()
                    owner=db.execute("SELECT owner FROM vm_sessions WHERE box=?",(bid,)).fetchone()['owner']
                    db.execute("INSERT INTO operations VALUES(?,?,'pause','[]')",(oid,bid))
                    db.execute("INSERT INTO jobs VALUES(?,?,?,?,'queued',NULL,?,NULL)",
                               (oid,bid,owner,'{"idle":true}',b['expires']))
                    self.audit(db,'clock','idle',bid)
                    continue
                elif j:
                    need(j['state']=='queued',409,'ALREADY_CLAIMED')
                    payload=json.loads(j['payload'])
                    action=db.execute('SELECT action FROM operations WHERE id=?',(j['id'],)).fetchone()['action']
                    action={'create':'boot','commands':'run','terminate':'stop'}.get(action,action)
                    if action=='boot' and b['parent']:
                        ref=self.checkpoints.get(b['parent'])
                        need(ref,409,'CHECKPOINT_LOST')
                        payload=dict(values=ref)
                    if action=='run' and b['state']=='PAUSED':
                        need(self.auto_wake and db.execute("SELECT 1 FROM sleepers WHERE box=? AND revision=?",
                             (bid,b['revision'])).fetchone(),409,'MANUAL_PAUSE')
                        # Keep the command queued until a verified resume commits.
                        action,payload,j='resume',{},None
                    else:
                        lease=uid()
                        db.execute("UPDATE jobs SET state='launched',lease=?,payload=NULL WHERE id=?",(lease,j['id']))
                    self.audit(db,'supervisor',action,bid)
            if action=='terminal':
                from .guest_terminal import drive
                drive(self,bid,channel,j,lease,payload['timeout'],deadline,record)
                continue
            if action=='sample' and time.monotonic()<pulse:
                time.sleep(.05)
                continue
            start=time.monotonic()
            timeout=payload.get('timeout',15)
            reply=(self.suspend(channel,bid,payload,timeout) if action=='pause'
                   else channel.call(action,payload.get('values'),timeout))
            need(time.monotonic()-start<=timeout,503,'TIMEOUT')
            pulse=time.monotonic()+.5
            with self.tx() as db:
                refused=reply.get('refusal')
                if refused:
                    need(action=='pause' and refused=='SNAPSHOT_SPACE' and reply['pids']>0
                         and reply['snapshot_bytes']==0,503,'BAD_REFUSAL')
                sample=record(self,db,bid,'sample' if refused else action,reply)
                current=jobs.active(db,bid)
                if j:
                    need(current and current['id']==j['id'] and current['lease']==lease and current['state']=='launched',409,'FENCED')
                    if action!='stop':
                        need(jobs.valid(db,current,int(self.clock())),409,'EXPIRED')
                if refused:
                    jobs.fail(self,db,current,refused)
                    db.execute("UPDATE boxes SET touched=? WHERE id=?",(int(self.clock()),bid))
                    continue
                if action=='stop':
                    if current and not j:
                        jobs.fail(self,db,current,'STOPPED')
                    v=db.execute("SELECT * FROM vm_sessions WHERE box=?",(bid,)).fetchone()
                    need(not reply['pids'] and self.fenced(db,v),503,'NOT_FENCED')
                    self.finish(db,b,sample)
                elif action in ('boot','pause','resume'):
                    if action=='pause':
                        self.paused(db,b,reply)
                        if payload.get('idle'):
                            db.execute("INSERT INTO sleepers VALUES(?,?)",(bid,b['revision']+1))
                    elif action=='resume':
                        self.checkpoints.pop(bid,None)
                        db.execute("DELETE FROM sleepers WHERE box=?",(bid,))
                    state='PAUSED' if action=='pause' else 'READY'
                    db.execute("UPDATE boxes SET state=?,revision=revision+?,touched=? WHERE id=?",
                               (state,int(action!='boot'),int(self.clock()),bid))
                elif action=='run':
                    db.execute("UPDATE boxes SET touched=? WHERE id=?",(int(self.clock()),bid))
                    result=reply['result']
                    seq=db.execute('SELECT sequence FROM vm_sessions WHERE box=?',(bid,)).fetchone()['sequence']
                    need(result['sequence']==seq+int(payload['values'] is not None),503,'SEQUENCE')
                    db.execute('UPDATE vm_sessions SET sequence=? WHERE box=?',(result['sequence'],bid))
                    jobs.append(db,j['id'],'stdout',json.dumps(result,separators=(',',':'))+'\n')
                if j:
                    jobs.append(db,j['id'],'exit','',0)
                    db.execute("UPDATE jobs SET state='succeeded' WHERE id=?",(j['id'],))
            if action=='stop' or (action=='pause' and reply.get('detach')):
                return

    def finish(self,db,b,sample):
        bid=b['id']
        amount=charge(self,sample)//DEN
        need(b['hold_day'] and amount<=self.hold,503,'METER')
        self.adjust(db,b,-self.hold,amount,b['hold_day'])
        db.execute("INSERT INTO journal VALUES(?,?,?,?,?,?,?)",
                   ('vm/'+bid,bid,b['hold_day'],sample['cpu'],sample['ram'],amount,MODE))
        self.seal(db,bid)
        self.audit(db,'supervisor','settle',bid)
