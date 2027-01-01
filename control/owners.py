"""Local federated project ownership. All checks run in the request transaction."""
import hashlib
import json
import re
import secrets

from .store import Pg, digest, need, uid, validate


def hosted(db):
    """Check under the control transaction's advisory lock, including on old replicas."""
    if not isinstance(db, Pg):
        return False
    state = db.execute("""SELECT to_regnamespace('vander_identity') IS NOT NULL AS installed,
        EXISTS (SELECT FROM audit WHERE actor='operator' AND action='hosted-enroll') AS enrolled,
        current_setting('transaction_isolation') AS isolation""").fetchone()
    need(state['installed'] == state['enrolled'] and state['isolation']=='read committed',
         503, 'IDENTITY_UNAVAILABLE')
    if state['installed']:
        db.execute("SET LOCAL search_path=pg_catalog,public,pg_temp")
        need(db.execute("SELECT 1 FROM vander_identity.policy WHERE id=1").fetchone(),
             503, 'IDENTITY_UNAVAILABLE')
    return state['installed']


def require_hosted(service):
    with service.tx(shared=True) as db:
        need(hosted(db),403,'ENROLLMENT_REQUIRED')
    service.require_identity = True


def check_member(db, credential, project, scopes):
    from .team import ROLES
    row = db.execute("""SELECT m.role,d.subject FROM public.bindings b
        JOIN public.members m USING(project,member)
        JOIN vander_identity.directory d USING(project,member)
        WHERE b.credential=? AND b.project=? AND NOT EXISTS
        (SELECT FROM vander_identity.disabled x WHERE x.subject=d.subject)""",
        (credential,project)).fetchone()
    need(row and (row['role']=='owner' or
         (row['role'] in ROLES and set(scopes)<=ROLES[row['role']])),403,'MEMBERSHIP')

    return row['subject']


def enrolled(db, project):
    return bool(db.execute("""SELECT 1 FROM audit WHERE action='require-owner-mfa'
        AND actor='operator' AND resource=?""", (project,)).fetchone())


def enroll(service, project, member):
    """Explicit, permanent cutover on a drained project. Invalidates old credentials."""
    need(re.fullmatch('[a-z0-9-]{1,48}', member))
    with service.tx() as db:
        need(not hosted(db),403,'HOSTED_IDENTITY')
        need(db.execute("SELECT 1 FROM tasks WHERE project=?", (project,)).fetchone(),404,"PROJECT")
        need(not db.execute("""SELECT 1 FROM tasks t JOIN boxes b ON b.task=t.id
              WHERE t.project=? AND b.state!='TERMINATED'""",(project,)).fetchone(),409,"DRAIN")
        if not enrolled(db, project):
            db.execute("""UPDATE credentials SET revoked=1
                       WHERE task IN (SELECT id FROM tasks WHERE project=?)""",(project,))
            service.audit(db,"operator","require-owner-mfa",project)
        db.execute("""INSERT INTO members VALUES(?,?,'owner')
                      ON CONFLICT(project,member) DO UPDATE SET role='owner'""",(project,member))
        db.execute("""UPDATE credentials SET revoked=1 WHERE id IN
                   (SELECT credential FROM bindings WHERE project=? AND member=?)""",(project,member))
        service.audit(db,"operator","assign-owner",project+"/"+member)


def session(service, project, member, task, nonce, expires):
    """Called only after OIDC verifies a single-use code, MFA and enrolled issuer."""
    with service.tx() as db:
        need(not hosted(db),403,'HOSTED_IDENTITY')
        need(enrolled(db,project) and db.execute("""SELECT 1 FROM members m JOIN tasks t
             ON m.project=t.project WHERE t.id=? AND t.project=? AND m.member=? AND m.role='owner'""",
             (task,project,member)).fetchone(),403,"MEMBERSHIP")
        now=int(service.clock())
        need(now<expires<=now+120,403,"EXPIRED")
        kid,secret=uid(),secrets.token_urlsafe(32)
        db.execute("INSERT INTO credentials VALUES(?,?,?,?,?,0)",(kid,digest(secret),task,'owner-mfa',expires))
        db.execute("INSERT INTO bindings VALUES(?,?,?,?)",(project,member,kid,'login/'+digest(nonce)))
        service.audit(db,'identity','owner-login',kid)
        return dict(id=kid,token=secret)


def authorize(db, row, method, path, data):
    binding=db.execute("""SELECT m.member,t.id,t.project,t.org,t.agent FROM members m
        JOIN bindings b ON m.project=b.project AND m.member=b.member
        JOIN tasks t ON t.project=b.project
        WHERE b.credential=? AND m.role='owner' AND t.id=?""",(row['id'],row['task'])).fetchone()
    need(binding and not row['revoked'],403,'MEMBERSHIP')
    if method=='POST' and path=='/v1/keys':
        validate(data,'IssueKey')
        need(data['project']==binding['project'] and data['task']==binding['id'],404,'NOT_FOUND')
    elif method=='DELETE' and re.fullmatch('/v1/keys/[a-f0-9]{32}',path):
        need(db.execute("""SELECT 1 FROM credentials WHERE id=? AND task=? AND scopes!='owner-mfa'""",
                        (path.split('/')[-1],row['task'])).fetchone(),404,'NOT_FOUND')
    else:
        need(False,403,'SCOPE')
    identity=json.dumps([binding[x] for x in ('org','project','agent','id','member')])
    return 'project-owner/'+hashlib.sha256(identity.encode()).hexdigest(),binding


def restrict_bootstrap(db, path, data):
    if path=='/v1/keys':
        validate(data,'IssueKey')
        project=data['project']
    else:
        target=db.execute("""SELECT t.project FROM credentials c JOIN tasks t ON c.task=t.id
                           WHERE c.id=?""",(path.split('/')[3],)).fetchone()
        if not target:
            return
        project=target['project']
    need(not enrolled(db,project),403,'OWNER_MFA')
