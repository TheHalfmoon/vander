"""Local trusted operator functions. No public management socket."""
import argparse
import hashlib
import hmac
import http.client
import json
import os
import re
from .store import need,uid
from .service import Service

from .team import ROLES, assign, issue

def provision(s,task,project,agent,org,cap):
    need(all(re.fullmatch('[a-z0-9-]{1,48}',x) for x in (task,project,agent,org)))
    need(140<=cap<=10**12)
    with s.tx() as db:
        need(not db.execute("""SELECT 1 FROM tasks WHERE id=? OR (project=? AND org<>?)
            OR (agent=? AND (project<>? OR org<>?))""",(task,project,org,agent,project,org)).fetchone(),409,'CONFLICT')
        need(not db.execute("""SELECT 1 FROM audit WHERE actor='owner' AND action='project-parent'
            AND resource LIKE ? AND resource<>?""",('%/'+project,org+'/'+project)).fetchone(),409,'CONFLICT')
        s.seed(db,task,project,agent,org,cap)
        s.audit(db,'operator','provision',task)

def limit(s,scope,cap):
    need(not scope.startswith(("task/","box/")),409,"IMMUTABLE_CAP")
    with s.tx() as db:
        row=s.budget(db,scope)
        need(row and row['spent']+row['held']<=cap<=10**12,409,'ENCUMBERED')
        db.execute('UPDATE budgets SET cap=? WHERE id=?',(cap,scope))
        s.audit(db,'operator','limit',scope)

def drain(s):
    with s.tx() as db:
        for b in db.execute("SELECT * FROM boxes WHERE state!='TERMINATED'").fetchall():
            s.stop(db,b,True)
            s.audit(db,'operator','drain',b['id'])
        db.execute('UPDATE credentials SET revoked=1')
        s.audit(db,'operator','revoke-all','cell')

def retire(s):
    """Retain the replay fingerprint, audit linkage and accounting records.

    One page under the operator write lock. SQLite BEGIN IMMEDIATE and PG's
    exclusive deployment gate serialize this with claims and user replays.
    """
    from .store import Pg
    with s.tx() as db:
        cutoff=int(s.clock())-s.limits.retention
        ref="(r.result::jsonb ->> 'id')" if isinstance(db,Pg) else "json_extract(r.result,'$.id')"
        rows=db.execute(f"""SELECT r.actor,r.request_key,o.id FROM requests r
            JOIN credentials c ON c.id=r.actor
            JOIN operations o ON o.id={ref}
            JOIN boxes b ON b.id=o.box AND b.task=c.task
            JOIN budgets u ON u.id='box/'||b.id AND u.held=0
            WHERE r.status=202 AND b.state='TERMINATED' AND b.expires<?
            AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.box=b.id AND
              (j.state NOT IN ('succeeded','failed') OR j.deadline>=?))
            ORDER BY b.expires,r.actor,r.request_key LIMIT 128""",(cutoff,cutoff)).fetchall()
        for row in rows:
            changed=db.execute("""UPDATE requests SET status=410,result='{}'
                WHERE actor=? AND request_key=? AND status=202""",(row['actor'],row['request_key']))
            need(changed.rowcount==1,409,'STALE')
            db.execute("UPDATE operations SET frames=NULL WHERE id=?",(row['id'],))
        if rows:
            s.audit(db,'operator','retire-operations',str(len(rows)))
        return dict(retired=len(rows))

def compact(s):
    # Only permanently revoked identities. Wall clock rollback cannot reauthorize these.
    with s.tx() as db:
        requests=db.execute('DELETE FROM requests WHERE actor IN (SELECT id FROM credentials WHERE revoked=1)').rowcount
        sent=db.execute('DELETE FROM outbox WHERE delivered=1 AND NOT EXISTS (SELECT 1 FROM deliveries d WHERE d.event=outbox.event)').rowcount
        return dict(requests=requests,delivered=sent)

def notify(s,port,secret):
    need(1024<=port<=65535 and len(secret)>=32)
    with s.tx() as db:
        now=int(s.clock())
        db.execute('DELETE FROM deliveries WHERE deadline<=?',(now,))
        row=db.execute("""SELECT a.* FROM audit a JOIN outbox o ON a.id=o.event
            WHERE o.delivered=0 AND NOT EXISTS (SELECT 1 FROM deliveries d WHERE d.event=a.id)
            ORDER BY a.happened,a.id LIMIT 1""").fetchone()
        if not row:
            return False
        token=uid()
        db.execute('INSERT INTO deliveries VALUES(?,?,?)',(row['id'],token,now+15))
        data=json.dumps(dict(row),sort_keys=True).encode()
    client=http.client.HTTPConnection('127.0.0.1',port,timeout=2)
    try:
        client.request('POST','/v1/audit',data,{'Content-Type':'application/json',
            'X-Vander-Signature':hmac.digest(secret.encode(),data,hashlib.sha256).hex()})
        ok=200<=client.getresponse().status<300
    finally:
        client.close()
    with s.tx() as db:
        need(db.execute('DELETE FROM deliveries WHERE event=? AND token=?',(row['id'],token)).rowcount==1,409,'STALE')
        if ok:
            db.execute('UPDATE outbox SET delivered=1 WHERE event=?',(row['id'],))
    need(ok,503,'RETRY')
    return True

if __name__=='__main__':
    os.umask(0o077)
    cli=argparse.ArgumentParser()
    cli.add_argument('--renewable-grants',action='store_true')
    cli.add_argument('--prices',type=argparse.FileType('r',encoding='utf8'))
    sub=cli.add_subparsers(dest='action',required=True)
    cmd=sub.add_parser('provision')
    for arg in ('task','project','agent','org'):
        cmd.add_argument(arg)
    cmd.add_argument('cap',type=int)
    cmd=sub.add_parser('limit')
    cmd.add_argument('scope')
    cmd.add_argument('cap',type=int)
    cmd=sub.add_parser('assign')
    cmd.add_argument('project')
    cmd.add_argument('member')
    cmd.add_argument('role',choices=[*ROLES,'disabled'])
    cmd=sub.add_parser('team-key')
    for arg in ('project','member','task','request_id'):
        cmd.add_argument(arg)
    sub.add_parser('invoice').add_argument('task')
    sub.add_parser('compact')
    sub.add_parser('retire')
    sub.add_parser('drain')
    sub.add_parser('notify').add_argument('port',type=int)
    cmd=sub.add_parser('grant')
    cmd.add_argument('project')
    cmd.add_argument('task')
    cmd.add_argument('role',choices=ROLES)
    cmd.add_argument('request_id')
    args=vars(cli.parse_args())
    action=args.pop('action')
    prices=args.pop('prices')
    factory=Service
    if args.pop('renewable_grants'):
        from .grants import RenewableService
        factory=RenewableService
    s=factory(os.environ['VANDER_DB'],os.environ['VANDER_OWNER'],prices=json.load(prices) if prices else None,
              mode=os.getenv('VANDER_BACKEND','simulation'))
    if action=='invoice':
        from .evidence import archive
        print(json.dumps(archive(s,args['task'],os.environ['VANDER_STATEMENT_KEY'].encode())))
    elif action=='retire':
        print(json.dumps(retire(s)))
    elif action=='compact':
        print(json.dumps(compact(s)))
    elif action=='assign':
        assign(s,**args)
    elif action=='team-key':
        print(json.dumps(issue(s,**args)))
    elif action=='grant':
        request_id=args.pop('request_id')
        args.update(scopes=sorted(ROLES[args.pop('role')]),ttl_s=900)
        print(json.dumps(s.request('POST','/v1/keys',s.owner,args,request_id)[1]))
    elif action=='notify':
        print(notify(s,args['port'],os.environ['VANDER_HOOK_SECRET']))
    else:
        {'limit':limit,'provision':provision,'drain':drain}[action](s,**args)
