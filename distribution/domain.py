"""Recovery gate for private, quiescent local stores. Never serve a candidate on error."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time

from .deletion import _audit, require


def _next(head, record):
    return hashlib.sha256(json.dumps([head,*record],separators=(",",":")).encode()).hexdigest()


def _target(kind, scope, item):
    require(all(type(x) is str for x in (kind,scope,item)),"invalid target")
    require(kind in {"organization","user","credential","snapshot","recording","volume"},"unknown class")
    require(re.fullmatch("[a-z0-9-]{1,48}",scope),"invalid scope")
    pattern = {"credential":"[a-f0-9]{32}","snapshot":"[a-f0-9]{32}",
               "recording":"[a-f0-9]{64}"}.get(kind,"[a-z0-9-]{1,48}")
    require(re.fullmatch(pattern,item) and (kind!="organization" or scope==item),"invalid object")


class Anchor:
    """Outside the restored domain. The caller retains the last acknowledged tip independently."""
    def __init__(self, path):
        self.path = path

    def create(self):
        os.close(os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600))
        seed = secrets.token_hex(32)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE origin(seed TEXT PRIMARY KEY);
                CREATE TABLE erased(n INTEGER PRIMARY KEY, kind TEXT, scope TEXT, object TEXT,
                    at_ns INTEGER, tip TEXT, UNIQUE(kind,scope,object));
                CREATE TABLE restorations(at_ns INTEGER,tip TEXT,backup TEXT);
            """)
            for table in ("origin","erased","restorations"):
                for action in ("UPDATE","DELETE"):
                    db.execute(f"""CREATE TRIGGER lock_{table}_{action} BEFORE {action} ON {table}
                        BEGIN SELECT RAISE(ABORT,'immutable'); END""")
            db.execute("INSERT INTO origin VALUES(?)",(seed,))
        return seed

    @contextmanager
    def locked(self, retained):
        require(self.path.is_file() and not self.path.is_symlink(),"missing deletion authority")
        with closing(sqlite3.connect(self.path.resolve().as_uri()+"?mode=rw",uri=True)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA synchronous=EXTRA")
            db.execute("BEGIN IMMEDIATE")
            (head,), = db.execute("SELECT seed FROM origin")
            acknowledged = retained == head
            rows = []
            for n,kind,scope,item,at,tip in db.execute("SELECT * FROM erased ORDER BY n"):
                _target(kind,scope,item)
                require(n==len(rows)+1 and _next(head,(n,kind,scope,item,at))==tip,"invalid history")
                head = tip
                acknowledged |= head == retained
                rows.append((kind,scope,item))
            require(acknowledged,"deletion checkpoint lost")
            yield db,head,rows

    def erase(self, retained, kind, scope, item):
        """Commit a durable deletion intent before touching any candidate copy."""
        _target(kind,scope,item)
        with self.locked(retained) as (db,head,rows):
            if (kind,scope,item) in rows:
                return head
            require(head==retained,"refresh deletion checkpoint")
            row = (len(rows)+1,kind,scope,item,time.time_ns())
            tip = _next(head,row)
            db.execute("INSERT INTO erased VALUES(?,?,?,?,?,?)",(*row,tip))
            return tip


def _open(stack,path):
    require(path.is_file() and not path.is_symlink(),"missing candidate")
    db = stack.enter_context(closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True)))
    stack.enter_context(db)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA secure_delete=ON")
    db.execute("BEGIN IMMEDIATE")
    require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"damaged candidate")
    return db


def manifest(cell, volumes, vault, recordings):
    """At backup time retain this digest outside the candidate. Only the single-store vault."""
    from control.vault import Vault
    require(type(vault) is Vault,"separate custody needs its own recovery gate")
    parts = [("cell",cell),("volumes",volumes)]
    parts += [("vault/"+p.name,p) for p in sorted(vault.directory.iterdir())]
    parts += [("clip/"+str(i),p) for i,p in enumerate(recordings)]
    hashes = []
    for role,path in parts:
        require(path.is_file() and not path.is_symlink() and path.stat().st_nlink==1,"not a private file")
        require(not any(path.with_name(path.name+suffix).exists()
                        for suffix in ("-wal","-journal","-shm")),"unsettled file")
        with path.open("rb") as stream:
            hashes.append([role,hashlib.file_digest(stream,"sha256").hexdigest()])
    return _next("vander-backup-v1",hashes)


def recover(anchor, retained, backup, cell, volumes, vault, recordings):
    """Offline candidates only. On any fault quarantine the entire set and repeat."""
    from contextlib import ExitStack
    require(re.fullmatch("[a-f0-9]{64}",backup),"expected backup digest")
    recordings = tuple(recordings)
    with anchor.locked(retained) as (authority,head,rows):
        require(backup==manifest(cell,volumes,vault,recordings),"backup manifest mismatch")
        with ExitStack() as stack:
            db = _open(stack,cell)
            vol = _open(stack,volumes)
            require(not db.execute("SELECT 1 FROM boxes WHERE state!='TERMINATED'").fetchone()
                    and not vol.execute("SELECT 1 FROM volumes WHERE writer IS NOT NULL").fetchone(),"drain first")
            orgs = {org for kind,org,_ in rows if kind=="organization"}
            users = {(p,u) for kind,p,u in rows if kind=="user"}
            projects = {}
            tasks = {}
            for task,project,org in db.execute("SELECT id,project,org FROM tasks"):
                require(projects.setdefault(project,org)==org,"ambiguous tenant")
                tasks[task] = org
            members = {(p,m) for p,m in db.execute("SELECT project,member FROM members")
                       if projects.get(p) in orgs or (p,m) in users}
            for kid,task,p,m in db.execute("""SELECT id,task,project,member FROM credentials
                                            LEFT JOIN bindings ON credential=id""").fetchall():
                org = tasks[task]
                if org in orgs or (p,m) in members or ("credential",org,kid) in rows:
                    db.execute("UPDATE credentials SET revoked=1,digest=? WHERE id=?",("erased/"+kid,kid))
                    db.execute("DELETE FROM requests WHERE actor=?",(kid,))
            for pair in members:
                db.execute("DELETE FROM bindings WHERE project=? AND member=?",pair)
                db.execute("DELETE FROM members WHERE project=? AND member=?",pair)
            for task,org in tasks.items():
                if org in orgs:
                    db.execute("DELETE FROM files WHERE box IN (SELECT id FROM boxes WHERE task=?)",(task,))
                    db.execute("UPDATE operations SET frames=NULL WHERE box IN (SELECT id FROM boxes WHERE task=?)",(task,))
                    db.execute("UPDATE jobs SET payload=NULL WHERE box IN (SELECT id FROM boxes WHERE task=?)",(task,))
            for vid,tenant in vol.execute("SELECT id,tenant FROM volumes").fetchall():
                if tenant in orgs or ("volume",tenant,vid) in rows:
                    for table in ("writes","trees","volumes"):
                        vol.execute(f"DELETE FROM {table} WHERE id=?",(vid,))
            with vault._tx() as registry:
                entries = registry.execute("SELECT sid,binding FROM snapshots").fetchall()
            for sid,binding in entries:
                org = tasks[json.loads(binding)[0]]
                if org in orgs or ("snapshot",org,sid) in rows:
                    require(vault.verify(vault.destroy(sid,binding,"stopped")),"unverified disposal")
            seen = set()
            for path in recordings:
                clip = _open(stack,path)
                (ref,binding,secret), = clip.execute("SELECT ref,binding,secret FROM clip")
                require(ref not in seen,"duplicate recording")
                seen.add(ref)
                data = json.loads(binding)
                owner,viewer = data["owner"],data["viewer"]
                org = tasks[owner["task"]]
                if (org in orgs or ("recording",org,ref) in rows or any(
                        (m["project"],m["member"]) in users for m in (owner,viewer))):
                    clip.execute("UPDATE clip SET secret=NULL")
                    if not db.execute("SELECT 1 FROM audit WHERE action='clip-withdrawn' AND resource=?",
                                      (ref,)).fetchone():
                        db.execute("INSERT INTO audit VALUES(?,?,'recordings','clip-withdrawn',?)",
                                   (secrets.token_hex(16),int(time.time()),ref))
            required = {r[0] for r in db.execute("SELECT resource FROM audit WHERE action='clip-consent'")}
            require(required <= seen,"incomplete recording custody inventory")
            require(not db.execute("PRAGMA foreign_key_check").fetchone(),"broken references")
            _audit(db,"restore-domain",backup+"/"+head)
        authority.execute("INSERT INTO restorations VALUES(?,?,?)",(time.time_ns(),head,backup))
    return head
