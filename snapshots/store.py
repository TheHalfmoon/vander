"""Local synthetic workspace snapshots. Never opens a guest path on the host."""
import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _path(name):
    if (not isinstance(name, str) or len(name.encode()) > 256 or "\\" in name
            or "\x00" in name or any(x in ("", ".", "..") for x in name.split("/"))):
        raise ValueError("invalid relative path")


class Store:
    """One connection per thread. Identity must come from a trusted caller."""

    def __init__(self, database, clock=time.time):
        self.clock = clock
        self.db = sqlite3.connect(database, isolation_level=None, timeout=3)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA foreign_keys=ON;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS clock(id INTEGER PRIMARY KEY, latest INTEGER);
        INSERT OR IGNORE INTO clock VALUES(1,0);
        CREATE TABLE IF NOT EXISTS nodes(
          tenant TEXT, id TEXT, kind TEXT, expires INTEGER, seed INTEGER,
          profile TEXT, touched INTEGER, lease INTEGER, revision INTEGER,
          manifest TEXT, PRIMARY KEY(tenant,id));
        CREATE TABLE IF NOT EXISTS blobs(
          tenant TEXT, sha TEXT, bytes BLOB, PRIMARY KEY(tenant,sha));
        CREATE TABLE IF NOT EXISTS files(
          tenant TEXT, id TEXT, path TEXT, sha TEXT,
          PRIMARY KEY(tenant,id,path),
          FOREIGN KEY(tenant,id) REFERENCES nodes(tenant,id) ON DELETE CASCADE,
          FOREIGN KEY(tenant,sha) REFERENCES blobs(tenant,sha));
        """)

    def close(self):
        self.db.close()

    @contextmanager
    def _transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            now = int(self.clock())
            if self.db.execute("UPDATE clock SET latest=? WHERE latest<=?", (now,now)).rowcount != 1:
                raise RuntimeError("clock regression")
            self.db.execute("SAVEPOINT operation")
            try:
                yield now
            except Exception:
                # Preserve the high-water mark even for refused operations.
                if self.db.in_transaction:
                    self.db.execute("ROLLBACK TO operation")
                    self.db.commit()
                raise
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _get(self, tenant, node, now, kind=None):
        row = self.db.execute("SELECT * FROM nodes WHERE tenant=? AND id=?", (tenant,node)).fetchone()
        if not row or row["expires"] <= now:
            raise LookupError("unavailable")
        if kind and row["kind"] != kind:
            raise RuntimeError("wrong lifecycle state")
        return row

    def _new(self, tenant, kind, expires, now, seed, profile):
        if not tenant or not profile or type(seed) is not int:
            raise ValueError("missing metadata")
        node = secrets.token_hex(16)
        self.db.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?,0,0,NULL)",
                        (tenant,node,kind,expires,seed,profile,now))
        return node

    def create(self, tenant, seed=0, profile="fixture-v1", ttl=3600):
        if type(ttl) is not int or not 30 <= ttl <= 3600:
            raise ValueError("invalid TTL")
        with self._transaction() as now:
            return self._new(tenant,"active",now+ttl,now,seed,profile)

    def write(self, tenant, node, path, data):
        _path(path)
        if type(data) is not bytes or len(data) > 65536:
            raise ValueError("file exceeds limit")
        with self._transaction() as now:
            self._get(tenant,node,now,"active")
            sha = _digest(data)
            self.db.execute("INSERT OR IGNORE INTO blobs VALUES(?,?,?)",(tenant,sha,data))
            self.db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?)",(tenant,node,path,sha))
            self.db.execute("UPDATE nodes SET touched=?,revision=revision+1 WHERE tenant=? AND id=?",
                            (now,tenant,node))
            if self.db.execute("SELECT COUNT(*) FROM files WHERE tenant=? AND id=?",
                               (tenant,node)).fetchone()[0] > 256:
                raise ValueError("workspace full")

    def read(self, tenant, node, path):
        _path(path)
        with self._transaction() as now:
            self._get(tenant,node,now,"active")
            row = self.db.execute("""SELECT f.sha,b.bytes FROM files f JOIN blobs b USING(tenant,sha)
                WHERE tenant=? AND id=? AND path=?""",(tenant,node,path)).fetchone()
            if not row:
                raise FileNotFoundError(path)
            if _digest(row["bytes"]) != row["sha"]:
                raise RuntimeError("content corruption")
            self.db.execute("UPDATE nodes SET touched=?,revision=revision+1 WHERE tenant=? AND id=?",
                            (now,tenant,node))
            return row["bytes"]

    def protect(self, tenant, node, seconds):
        if type(seconds) is not int or not 1 <= seconds <= 300:
            raise ValueError("invalid lease")
        with self._transaction() as now:
            row = self._get(tenant,node,now,"active")
            until = min(row["expires"],max(now+seconds,row["lease"]))
            self.db.execute("UPDATE nodes SET lease=?,revision=revision+1 WHERE tenant=? AND id=?",
                            (until,tenant,node))
            return until

    def idle(self, tenant, node):
        with self._transaction() as now:
            row = self._get(tenant,node,now,"active")
            age = now - max(row["touched"],row["lease"])
            return ("active" if age < 120 else "warn" if age < 150 else "eligible", row["revision"])

    def _manifest(self, row):
        refs = []
        for entry in self.db.execute("""SELECT path,sha,bytes FROM files LEFT JOIN blobs USING(tenant,sha)
                WHERE tenant=? AND id=? ORDER BY path""", (row["tenant"],row["id"])):
            if entry["bytes"] is None or _digest(entry["bytes"]) != entry["sha"]:
                raise RuntimeError("content corruption")
            refs.append((entry["path"],entry["sha"]))
        value = [row["tenant"],row["id"],row["seed"],row["profile"],row["expires"],refs]
        return _digest(json.dumps(value,separators=(",",":")).encode())

    def _clone(self, row, kind, expires, now):
        new = self._new(row["tenant"],kind,expires,now,row["seed"],row["profile"])
        self.db.execute("""INSERT INTO files SELECT tenant,?,path,sha FROM files
            WHERE tenant=? AND id=?""",(new,row["tenant"],row["id"]))
        return new

    def checkpoint(self, tenant, node, *, retention=86400):
        if type(retention) is not int or not 1 <= retention <= 604800:
            raise ValueError("retention")
        with self._transaction() as now:
            row = self._get(tenant,node,now,"active")
            if row["lease"] > now:
                raise RuntimeError("busy")
            new = self._clone(row,"sealed",now+retention,now)
            digest = self._manifest(self._get(tenant,new,now))
            self.db.execute("UPDATE nodes SET manifest=? WHERE tenant=? AND id=?", (digest,tenant,new))
            return new

    def fork(self, tenant, checkpoint, *, profile, ttl=3600):
        if type(ttl) is not int or not 30 <= ttl <= 3600:
            raise ValueError("invalid TTL")
        with self._transaction() as now:
            row = self._get(tenant,checkpoint,now,"sealed")
            if row["profile"] != profile or self._manifest(row) != row["manifest"]:
                raise RuntimeError("incompatible or corrupted checkpoint")
            return self._clone(row,"active",now+ttl,now)

    def pause_idle(self, tenant, node, expected_revision):
        with self._transaction() as now:
            row = self._get(tenant,node,now,"active")
            if (row["revision"] != expected_revision or
                    now - max(row["touched"],row["lease"]) < 150):
                raise RuntimeError("busy or changed")
            digest = self._manifest(row)
            self.db.execute("""UPDATE nodes SET kind='paused',manifest=?,revision=revision+1
                WHERE tenant=? AND id=?""",(digest,tenant,node))

    def resume(self, tenant, node, profile):
        with self._transaction() as now:
            row = self._get(tenant,node,now,"paused")
            if row["profile"] != profile or self._manifest(row) != row["manifest"]:
                raise RuntimeError("restore refused")
            self.db.execute("""UPDATE nodes SET kind='active',manifest=NULL,touched=?,revision=revision+1
                WHERE tenant=? AND id=?""",(now,tenant,node))
            return row["seed"]

    def delete(self, tenant, node):
        with self._transaction():
            self.db.execute("DELETE FROM nodes WHERE tenant=? AND id=?",(tenant,node))

    def sweep(self):
        with self._transaction() as now:
            if self.db.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("reference corruption")
            for row in self.db.execute("SELECT * FROM nodes WHERE kind!='active'"):
                if row["manifest"] != self._manifest(row):
                    raise RuntimeError("manifest corruption")
            expired = self.db.execute("DELETE FROM nodes WHERE expires<=?",(now,)).rowcount
            garbage = self.db.execute("""DELETE FROM blobs WHERE NOT EXISTS(
                SELECT 1 FROM files WHERE files.tenant=blobs.tenant AND files.sha=blobs.sha)""").rowcount
            return expired,garbage
