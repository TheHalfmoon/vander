"""Serial transaction boundary for single-cell synthetic runs."""
import hashlib
from .policy import Limits
import json
import secrets
import sqlite3
import time
import threading
from collections import deque
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from pathlib import Path

BASE=Path(__file__).parent
SCHEMA=json.loads((BASE.parent/'docs/vander/api.json').read_text('utf8'))['components']['schemas']
DEN=3600000000*1024
DEFAULT=dict(tariff='shadow-v1',cpu_u_per_hour=25000,ram_u_per_gib_hour=8000,
             stored_u_per_gib_hour=150)

def uid():
    return secrets.token_hex(16)

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

class Problem(Exception):
    def __init__(self,status,code,**fields):
        self.status=status
        self.body=dict(code=code,retryable=status in (429,503),request_id=uid(),**fields)
        super().__init__(code)

def need(ok,status=400,code='INVALID'):
    if not ok:
        raise Problem(status,code)

def validate(value,rule):
    if isinstance(rule,str):
        rule=SCHEMA[rule]
    need(type(value) is {'object':dict,'integer':int,'string':str,'array':list}[rule['type']])
    if 'enum' in rule:
        need(value in rule['enum'])
    if type(value) is dict:
        need(set(value)==set(rule['required']))
        for k,v in value.items():
            validate(v,rule['properties'][k])
    elif type(value) is list:
        need(rule.get('minItems',0)<=len(value)<=rule.get('maxItems',64))
        for item in value:
            validate(item,rule['items'])
        if rule.get('uniqueItems'):
            need(len(value)==len(set(value)))
    elif type(value) is int:
        need(rule.get('minimum',0)<=value<=rule.get('maximum',10**12))
    else:
        need(rule.get('minLength',0)<=len(value)<=rule.get('maxLength',65536) and '\x00' not in value)
        value.encode('utf8')

def day(now):
    return datetime.fromtimestamp(now,timezone.utc).date().isoformat()

class Store:
    profile_prefix=''
    def __init__(self,path,owner,cap=1000000,prices=None,clock=time.time,idle=150,fifo=False,mode='simulation',bootstrap=True,limits=None):
        if len(owner)<32 or not owner.isascii() or not owner.isprintable():
            raise ValueError('Use a random owner token of at least 32 ASCII characters')
        need(mode in ('simulation','linux-dev','linux-fixture') or (mode=='firecracker-dev' and getattr(self,'vm_backend',False)),400,'BACKEND')
        self.mode=mode
        self.limits=limits or Limits()
        need(isinstance(self.limits,Limits))
        self.parallel=threading.local()
        self.fifo=fifo
        self.waiters=deque()
        self.turn=threading.Condition()
        self.path,self.owner,self.clock,self.idle=str(path),owner,clock,idle
        self.prices=dict(prices or DEFAULT)
        need(set(self.prices)==set(DEFAULT) and type(self.prices['tariff']) is str and self.prices['tariff'])
        for k,v in self.prices.items():
            if k!='tariff':
                need(type(v) is int and 0<v<=1000000)
        self.hold=max(140,(self.units(12400000,4096*6000000)+DEN-1)//DEN)
        profile=self.profile_prefix+mode
        with self.tx(init=bootstrap) as db:
            if bootstrap:
                if mode!='simulation' and not db.execute('SELECT 1 FROM profile').fetchone():
                    need(not db.execute('SELECT 1 FROM boxes').fetchone(),409,'FRESH_DB_REQUIRED')
                db.execute('INSERT INTO profile VALUES(1,?) ON CONFLICT DO NOTHING',(profile,))
            need(db.execute('SELECT backend FROM profile WHERE id=1').fetchone()['backend']==profile,409,'BACKEND_MISMATCH')
            if not bootstrap:
                need(json.loads(db.execute('SELECT config FROM settings WHERE id=1').fetchone()['config'])==self.prices,409,'TARIFF_MISMATCH')
                return
            cfg=json.dumps(self.prices,sort_keys=True)
            db.execute('INSERT INTO settings VALUES(1,?) ON CONFLICT DO NOTHING',(cfg,))
            need(db.execute('SELECT config FROM settings WHERE id=1').fetchone()['config']==cfg,409,'TARIFF_MISMATCH')
            self.seed(db,'demo-task','demo','demo-agent','demo-org',cap)

    @contextmanager
    def tx(self,init=False,shared=False):
        self.parallel.enabled=shared
        try:
            with self._tx(init) as db:
                yield db
        finally:
            self.parallel.enabled=False

    def pg_gate(self,db):
        db.execute("SET LOCAL lock_timeout='5s'")
        if getattr(self.parallel,'enabled',False):
            db.execute('SELECT pg_advisory_xact_lock_shared(80731429)')
        else:
            db.execute('SELECT pg_advisory_xact_lock(80731429)')

    @staticmethod
    def lock_task(db,task,attempt=False):
        if isinstance(db,Pg):
            if attempt:
                return db.execute('SELECT pg_try_advisory_xact_lock(301,hashtext(?)) ok',(task,)).fetchone()['ok']
            db.execute('SELECT pg_advisory_xact_lock(301,hashtext(?))',(task,))
        return True

    @contextmanager
    def job_tx(self,oid):
        with self.tx(shared=True) as db:
            row=db.execute('SELECT b.task FROM boxes b JOIN jobs j ON b.id=j.box WHERE j.id=?',(oid,)).fetchone()
            need(row,409,'LOST')
            self.lock_task(db,row['task'])
            yield db

    @contextmanager
    def _tx(self,init=False):
        if not self.fifo or self.path.startswith(('postgresql://','postgres://')):
            with self.transaction(init) as db:
                yield db
            return
        # FIFO within this SQLite service. The database still arbitrates other processes.
        ticket=object()
        with self.turn:
            self.waiters.append(ticket)
        try:
            with self.turn:
                need(self.turn.wait_for(lambda:self.waiters[0] is ticket,timeout=10),503,'BUSY')
            with self.transaction(init) as db:
                yield db
        finally:
            with self.turn:
                self.waiters.remove(ticket)
                self.turn.notify_all()

    @contextmanager
    def transaction(self,init):
        pg=self.path.startswith(('postgresql://','postgres://'))
        if pg:
            import psycopg
            from psycopg.rows import dict_row
            db=psycopg.connect(self.path,row_factory=dict_row,connect_timeout=5)
        else:
            db=sqlite3.connect(self.path,timeout=10)
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA secure_delete=ON')
            db.execute('BEGIN IMMEDIATE')
        with closing(db),db:
            if pg:
                self.pg_gate(db)
            if init:
                for sql in (BASE/'schema.sql').read_text().split(';'):
                    if sql.strip():
                        db.execute(sql.replace('CREATE VIEW IF NOT EXISTS','CREATE OR REPLACE VIEW') if pg else sql)
                if not pg:
                    for table in ('journal','samples','audit','movements','statements','credits'):
                        for action in ('UPDATE','DELETE'):
                            db.execute(f"CREATE TRIGGER IF NOT EXISTS locked_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable'); END")
            yield Pg(db) if pg else db

    def seed(self,db,task,project,agent,org,cap):
        db.execute('INSERT INTO tasks VALUES(?,?,?,?) ON CONFLICT DO NOTHING',(task,project,agent,org))
        for scope in ['task/'+task,'agent/'+agent,'project/'+project,'org/'+org,'wallet/'+org]:
            db.execute('INSERT INTO budgets(id,cap) VALUES(?,?) ON CONFLICT DO NOTHING',(scope,cap))

    def units(self,cpu,ram):
        return cpu*1024*self.prices['cpu_u_per_hour']+ram*self.prices['ram_u_per_gib_hour']

    def audit(self,db,actor,action,resource):
        event=uid()
        db.execute('INSERT INTO audit VALUES(?,?,?,?,?)',(event,int(self.clock()),actor,action,resource))
        db.execute('INSERT INTO outbox(event) VALUES(?)',(event,))

    def budget(self,db,k):
        return db.execute('SELECT * FROM budgets WHERE id=?',(k,)).fetchone()

    def adjust(self,db,box,held,spent,period):
        t=db.execute('SELECT * FROM tasks WHERE id=?',(box['task'],)).fetchone()
        org=t['org']
        if isinstance(db,Pg):
            db.execute('SELECT pg_advisory_xact_lock(302,hashtext(?))',(org,))
        keys=['box/'+box['id'],'task/'+t['id'],'project/'+t['project'],'agent/'+t['agent'],'org/'+org,'wallet/'+org]
        for p in (period,period[:7]):
            k='period/'+org+'/'+p
            db.execute('INSERT INTO budgets(id,cap) VALUES(?,?) ON CONFLICT DO NOTHING',(k,self.budget(db,'org/'+org)['cap']))
            keys.append(k)
        seq=db.execute('SELECT coalesce(max(seq),0)+1 n FROM movements WHERE box=?',(box['id'],)).fetchone()['n']
        db.execute('INSERT INTO movements VALUES(?,?,?,?,?)',(box['id'],seq,period,held,spent))
        for k in sorted(keys):
            row=db.execute('SELECT * FROM budgets WHERE id=?'+(' FOR UPDATE' if isinstance(db,Pg) else ''),(k,)).fetchone()
            need(row['spent']+row['held']+spent+held<=row['cap'],422,'BUDGET')
            if k.startswith('task/') and spent>0:
                for mark in (80,95,100):
                    if row['spent']*100<row['cap']*mark<=(row['spent']+spent)*100:
                        self.audit(db,'controller','budget-'+str(mark),t['id'])
            db.execute('UPDATE budgets SET held=held+?,spent=spent+? WHERE id=?',(held,spent,k))

    def reserve(self,db,box,period):
        need(not box['hold_day'],409,'ACTIVE_HOLD')
        self.adjust(db,box,self.hold,0,period)
        db.execute('UPDATE boxes SET hold_day=? WHERE id=?',(period,box['id']))

    def release(self,db,box):
        if box['hold_day']:
            self.adjust(db,box,-self.hold,0,box['hold_day'])
            db.execute('UPDATE boxes SET hold_day=NULL WHERE id=?',(box['id'],))

    def periods(self,db,bid):
        return self.grouped(db,'box=?',(bid,)).get(bid,[])

    def grouped(self,db,clause,args):
        result={}
        for row in db.execute('SELECT box,day,sum(cpu) c,sum(ram) r,sum(debit) d FROM journal WHERE '+clause+' GROUP BY box,day ORDER BY box,day',args):
            cpu,ram,total=map(int,(row['c'],row['r'],row['d']))
            gross,residual=divmod(self.units(cpu,ram),DEN)
            result.setdefault(row['box'],[]).append(dict(utc_day=row['day'],gross_u=gross,refund_u=gross-total,
                               residual=residual,absorbed_u=0,cpu_us=cpu,ram_mib_us=ram,stored_mib_us=0))
        return result

    def settle(self,db,box,event,period,cpu=500000,ram=4096000000,source='simulated'):
        # Synthetic 1s quantum, 0.5 CPU-s. No host or guest samples are billed.
        bid=box['id']
        need(box['hold_day']==period,409,'RENEW_REQUIRED')
        before=sum(x['residual'] for x in self.grouped(db,'box=? AND day=?',(bid,period)).get(bid,[]))
        amount=(before+self.units(cpu,ram))//DEN
        need(amount<=self.hold,503,'METER')
        self.adjust(db,box,-self.hold,amount,period)
        db.execute('INSERT INTO journal VALUES(?,?,?,?,?,?,?)',(event,bid,period,cpu,ram,amount,source))
        db.execute('UPDATE boxes SET hold_day=NULL WHERE id=?',(bid,))

    def refund(self,db,bid,period,amount,reference,original=None):
        need(type(amount) is int and amount>0)
        row=db.execute('SELECT t.org,b.task FROM tasks t JOIN boxes b ON t.id=b.task WHERE b.id=?',(bid,)).fetchone()
        need(row,404,'NOT_FOUND')
        self.lock_task(db,row['task'])
        if isinstance(db,Pg):
            db.execute('SELECT pg_advisory_xact_lock(302,hashtext(?))',(row['org'],))
        key='refund/'+reference
        old=db.execute('SELECT * FROM journal WHERE id=?',(key,)).fetchone()
        if old:
            need((old['box'],old['day'],old['debit'])==(bid,period,-amount),409,'CONFLICT')
            if original is not None:
                need(db.execute('SELECT 1 FROM credits WHERE reversal=? AND original=? AND amount=?',(key,original,amount)).fetchone(),409,'CONFLICT')
            return
        parts=[]
        remaining=amount
        for entry in db.execute('''SELECT j.id,j.debit-coalesce(sum(c.amount),0) available
            FROM journal j LEFT JOIN credits c ON j.id=c.original WHERE j.box=? AND j.day=? AND j.debit>0
            GROUP BY j.id,j.debit ORDER BY j.id''',(bid,period)).fetchall():
            if original is not None and original!=entry['id']:
                continue
            take=min(remaining,int(entry['available']))
            if take>0:
                parts.append((key,entry['id'],take))
                remaining-=take
        need(not remaining,422,'EXCESS_REFUND')
        need(not db.execute('''SELECT j.id FROM journal j LEFT JOIN credits c ON j.id=c.reversal
            WHERE j.box=? AND j.debit<0 GROUP BY j.id,j.debit HAVING -j.debit<>coalesce(sum(c.amount),0)''',(bid,)).fetchone(),409,'LEGACY_CREDIT')
        db.execute('INSERT INTO journal VALUES(?,?,?,?,?,?,?)',(key,bid,period,0,0,-amount,'refund'))
        for part in parts:
            db.execute('INSERT INTO credits VALUES(?,?,?)',part)
        need(db.execute('UPDATE budgets SET spent=spent-? WHERE id=? AND spent>=?',(amount,'wallet/'+row['org'],amount)).rowcount==1,409,'WALLET')
        self.audit(db,'operator','refund',bid)

class Pg:
    def __init__(self,db):
        self.db=db
    def execute(self,sql,args=()):
        return self.db.execute(sql.replace('?','%s'),args)
