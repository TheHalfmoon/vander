"""Hosted OIDC. A single pinned provider per dedicated PG18 control database."""
from contextlib import contextmanager
import re
import secrets

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from control import migration, owners, team
from control.store import digest, uid
from .oidc import OIDC, require


def install(admin_dsn, issuer, audience, public_key):
    """Drained, one-way cutover. Return the cell-specific scope for signed updates."""
    import psycopg
    require(re.fullmatch(r"https://[a-zA-Z0-9.-]+", issuer))
    require(type(audience) is str and 0 < len(audience) <= 200)
    Ed25519PublicKey.from_public_bytes(public_key)
    scope = secrets.token_hex(32)
    with psycopg.connect(admin_dsn, connect_timeout=5) as db:
        db.execute("SET LOCAL search_path=pg_catalog,public,pg_temp")
        db.execute("SET LOCAL lock_timeout='5s'")
        db.execute("SELECT pg_advisory_xact_lock(80731429)")
        migration.check(db, migration.EXPANDED)
        require(not db.execute("SELECT 1 FROM boxes WHERE state!='TERMINATED' LIMIT 1").fetchone())
        require(not db.execute("SELECT 1 FROM jobs WHERE state NOT IN ('failed','succeeded') LIMIT 1").fetchone())
        require(not db.execute("SELECT 1 FROM audit WHERE actor='operator' AND action='hosted-enroll'").fetchone())
        db.execute((migration.SQL/'004_identity.sql').read_text('utf8'))
        db.execute("INSERT INTO vander_identity.policy VALUES (1,%s,%s,%s,%s)",
                   (scope,issuer,audience,public_key))
        event = uid()
        db.execute("""INSERT INTO public.audit VALUES
            (%s,floor(extract(epoch FROM clock_timestamp())),'operator','hosted-enroll',%s)""",
            (event,scope))
        db.execute("INSERT INTO public.outbox(event) VALUES (%s)",(event,))
    return scope


class _Cursor:
    """Use tuple rows for the shared OIDC verifier on this same transaction."""
    def __init__(self, db):
        from psycopg.rows import tuple_row
        self.cursor = db.db.cursor(row_factory=tuple_row)

    def execute(self, sql, args=()):
        return self.cursor.execute(sql.replace('?', '%s'), args)


class HostedOIDC(OIDC):
    _hosted = True

    def __init__(self, service):
        self.service = service
        owners.require_hosted(service)
        with service.tx(shared=True) as db:
            row = db.execute("SELECT * FROM vander_identity.policy WHERE id=1").fetchone()
            self.issuer, self.audience, self.scope = row['issuer'], row['audience'], row['scope']
            self.key = Ed25519PublicKey.from_public_bytes(row['root'])

    @contextmanager
    def transaction(self):
        with self.service.tx() as db:
            require(owners.hosted(db))
            db.execute("SET LOCAL search_path=pg_catalog,vander_identity,public,pg_temp")
            require(db.execute("SELECT FROM vander_identity.policy WHERE id=1 AND scope=?",
                               (self.scope,)).fetchone() is not None)
            yield _Cursor(db)

    def challenge(self, subject, project, task):
        nonce = secrets.token_urlsafe(32)
        with self.transaction() as db:
            now = int(self.service.clock())
            db.execute("DELETE FROM challenges WHERE issued<=?", (now-120,))
            require(db.execute("""INSERT INTO challenges
                SELECT ?,d.subject,d.project,t.id,? FROM directory d
                JOIN public.members m USING(project,member)
                JOIN public.tasks t ON t.project=d.project
                WHERE d.subject=? AND d.project=? AND t.id=? AND m.role!='disabled'
                AND NOT EXISTS (SELECT FROM disabled WHERE subject=d.subject)""",
                (nonce,now,subject,project,task)).rowcount == 1)
        return nonce

    def _mint(self, db, subject, project, task, nonce, expires, owner):
        row = db.execute("""SELECT member,role FROM directory JOIN public.members USING(project,member)
            WHERE subject=? AND project=? AND EXISTS
            (SELECT FROM public.tasks WHERE id=? AND project=?)""",
            (subject,project,task,project)).fetchone()
        require(row and (row[1]=='owner' if owner else row[1] in team.ROLES))
        member, role = row
        scopes = 'owner-mfa' if owner else ' '.join(sorted(team.ROLES[role]))
        kid, token = uid(), secrets.token_urlsafe(32)
        db.execute("INSERT INTO public.credentials VALUES(?,?,?,?,?,0)",
                   (kid,digest(token),task,scopes,expires))
        db.execute("INSERT INTO public.bindings VALUES(?,?,?,?)",(project,member,kid,'login/'+digest(nonce)))
        self.service.audit(db,'identity','owner-login' if owner else 'member-login',kid)
        return dict(id=kid,token=token)

    def _revoke(self, db, subject, project, member):
        db.execute("""UPDATE public.credentials SET revoked=1 WHERE revoked=0 AND id IN
            (SELECT credential FROM public.bindings WHERE project=? AND member=?)""",(project,member))
        db.execute("UPDATE public.members SET role='disabled' WHERE project=? AND member=?",(project,member))
        db.execute("DELETE FROM directory WHERE subject=? AND project=?",(subject,project))
        self.service.audit(db,'identity','assign-disabled',project+'/'+member)

    def synchronize(self, compact):
        """Apply a signed full snapshot. Omission revokes. Explicit offboarding is irreversible."""
        with self.transaction() as db:
            event = self._administration(compact,'vander-members+jwt',{'generation','members'})
            generation = event['generation']
            require(type(generation) is int and 0 < generation < 2**63)
            require(db.execute("UPDATE snapshot SET generation=? WHERE id=1 AND generation<?",
                               (generation,generation)).rowcount == 1)
            require(type(event['members']) is list)
            desired, seen = {}, set()
            for item in event['members']:
                require(type(item) is dict and set(item)=={'sub','project','member','role'})
                subject, project, member, role = (item[k] for k in ('sub','project','member','role'))
                require(type(subject) is str and 0 < len(subject) <= 200 and '\0' not in subject)
                require(all(type(v) is str and re.fullmatch('[a-z0-9-]{1,48}',v) for v in (project,member)))
                require(role in (*team.ROLES,'owner'))
                require((subject,project) not in desired and (project,member) not in seen)
                require(not db.execute("SELECT 1 FROM disabled WHERE subject=?",(subject,)).fetchone())
                require(db.execute("SELECT 1 FROM public.tasks WHERE project=?",(project,)).fetchone())
                desired[subject,project] = member,role
                seen.add((project,member))
            for subject,project,member,role in db.execute("""SELECT subject,project,member,role
                FROM directory JOIN public.members USING(project,member)""").fetchall():
                if desired.get((subject,project)) == (member,role):
                    del desired[subject,project]
                else:
                    self._revoke(db,subject,project,member)
            for (subject,project),(member,role) in desired.items():
                db.execute("""INSERT INTO public.members VALUES(?,?,?)
                    ON CONFLICT(project,member) DO UPDATE SET role=excluded.role""",(project,member,role))
                db.execute("INSERT INTO directory VALUES(?,?,?)",(subject,project,member))
                self.service.audit(db,'identity','assign-'+role,project+'/'+member)
            self.service.audit(db,'identity','directory-sync',str(generation))

    def disable(self, subject):
        require(type(subject) is str and 0 < len(subject) <= 200 and '\0' not in subject)
        with self.transaction() as db:
            if db.execute("INSERT INTO disabled VALUES(?) ON CONFLICT DO NOTHING",(subject,)).rowcount:
                for project,member in db.execute("SELECT project,member FROM directory WHERE subject=?",
                                                  (subject,)).fetchall():
                    self._revoke(db,subject,project,member)
                self.service.audit(db,'identity','disable-subject',digest(subject))
