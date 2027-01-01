"""Project membership for a trusted local operator. Public clients only receive task keys."""
import re
import secrets
from .store import uid,need,digest

ROLES={'observer':{'read'},'developer':{'read','run','files','stop'},'lead':{'read','run','files','stop','fork'}}

def assign(service,project,member,role):
    need(re.fullmatch('[a-z0-9-]{1,48}',member) and role in (*ROLES,'disabled'))
    with service.tx() as db:
        from .owners import hosted
        need(not hosted(db),403,'HOSTED_IDENTITY')
        need(db.execute('SELECT 1 FROM tasks WHERE project=?',(project,)).fetchone(),404,'PROJECT')
        db.execute("""INSERT INTO members(project,member,role) VALUES(?,?,?)
            ON CONFLICT(project,member) DO UPDATE SET role=excluded.role""",(project,member,role))
        db.execute("""UPDATE credentials SET revoked=1 WHERE id IN
            (SELECT credential FROM bindings WHERE project=? AND member=?)""",(project,member))
        service.audit(db,'operator','assign-'+role,project+'/'+member)

def issue(service,project,member,task,request_id):
    need(re.fullmatch('[a-zA-Z0-9-]{1,80}',request_id))
    with service.tx() as db:
        from .owners import hosted
        need(not hosted(db),403,'HOSTED_IDENTITY')
        from .owners import enrolled
        need(not enrolled(db, project),403,'OWNER_MFA')
        row=db.execute('SELECT role FROM members WHERE project=? AND member=?',(project,member)).fetchone()
        need(row and row['role'] in ROLES,403,'MEMBERSHIP')
        need(db.execute('SELECT 1 FROM tasks WHERE id=? AND project=?',(task,project)).fetchone(),404,'TASK')
        prior=db.execute('SELECT credential FROM bindings WHERE project=? AND member=? AND request_id=?',
                         (project,member,request_id)).fetchone()
        if prior:
            db.execute('UPDATE credentials SET revoked=1 WHERE id=?',(prior['credential'],))
            service.audit(db,'operator','lost-key-revoke',prior['credential'])
            return dict(revoked=prior['credential'])
        token=secrets.token_urlsafe(32)
        kid=uid()
        db.execute('INSERT INTO credentials VALUES(?,?,?,?,?,0)',
                   (kid,digest(token),task,' '.join(sorted(ROLES[row['role']])),int(service.clock())+900))
        db.execute('INSERT INTO bindings VALUES(?,?,?,?)',(project,member,kid,request_id))
        service.audit(db,'operator','team-key',kid)
        return dict(id=kid,token=token)
