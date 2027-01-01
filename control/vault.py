"""Local checkpoint keys and irreversible lifecycle records outside controller backups."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
import re
import sqlite3
import stat
import time

from lab import portable


_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots(
 sid TEXT PRIMARY KEY NOT NULL, binding TEXT NOT NULL,
 expires INTEGER NOT NULL, size INTEGER NOT NULL,
 fingerprint BLOB NOT NULL UNIQUE, secret BLOB,
 reason TEXT, revoked_at INTEGER, removed_at INTEGER,
 CHECK ((secret IS NOT NULL AND length(secret)=32 AND reason IS NULL
         AND revoked_at IS NULL AND removed_at IS NULL)
     OR (secret IS NULL AND reason IS NOT NULL AND revoked_at IS NOT NULL))
)
"""
_RECEIPT = "sid,binding,expires,size,reason,revoked_at,removed_at"


def _number(value):
    return type(value) is int and 0 <= value < 2**63


def _validate(sid, binding):
    if (type(sid) is not str or not re.fullmatch("[0-9a-f]{32}", sid)
            or type(binding) is not str):
        raise ValueError("invalid checkpoint identity")
    fields = json.loads(binding)
    if (type(fields) is not list or len(fields) != 5
            or not all(type(v) is str and v for v in fields[:2])
            or not all(_number(v) for v in fields[2:])
            or json.dumps(fields, separators=(",", ":")) != binding):
        raise ValueError("invalid checkpoint binding")
    return fields[-1]


class Vault:
    def __init__(self, directory):
        self.directory = portable._directory(directory)
        self.path = self.directory / "vault.sqlite"
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        os.close(fd)
        with self._tx() as db:
            db.execute(_SCHEMA)
        portable._sync(self.directory)

    @contextmanager
    def _tx(self):
        portable._directory(self.directory)
        info = self.path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise PermissionError("private checkpoint registry required")
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True)) as db, db:
            db.row_factory = sqlite3.Row
            if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise RuntimeError("unexpected vault journal mode")
            db.execute("PRAGMA synchronous=EXTRA")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def register(self, sid, key, binding, expires, size):
        if (not _number(expires) or expires != _validate(sid, binding)
                or type(key) is not bytes or len(key) != 32
                or not _number(size) or not size):
            raise ValueError("invalid checkpoint registration")
        with self._tx() as db:
            db.execute("""INSERT INTO snapshots(sid,binding,expires,size,fingerprint,secret)
                          VALUES (?,?,?,?,?,?)""",
                       (sid, binding, expires, size, hashlib.sha256(key).digest(), key))

    def authorize(self, sid, binding, now):
        _validate(sid, binding)
        if not _number(now):
            raise ValueError("invalid checkpoint time")
        with self._tx() as db:
            row = db.execute("""SELECT secret FROM snapshots
                                WHERE sid=? AND binding=? AND expires>? AND secret IS NOT NULL""",
                             (sid, binding, now)).fetchone()
            if row:
                return row["secret"]
            # Commit observed expiry even if a later wall clock moves backwards.
            db.execute("""UPDATE snapshots SET secret=NULL,reason='expired',revoked_at=?
                          WHERE sid=? AND binding=? AND expires<=? AND secret IS NOT NULL""",
                       (now, sid, binding, now))
        raise PermissionError("checkpoint unavailable")

    def destroy(self, sid, binding, reason):
        _validate(sid, binding)
        if reason not in ("consumed", "stopped", "expired", "orphan"):
            raise ValueError("invalid disposal reason")
        with self._tx() as db:
            row = db.execute("SELECT 1 FROM snapshots WHERE sid=? AND binding=?",
                             (sid, binding)).fetchone()
            if not row:
                raise PermissionError("checkpoint unavailable")
            db.execute("""UPDATE snapshots SET secret=NULL,reason=?,revoked_at=?
                          WHERE sid=? AND secret IS NOT NULL""", (reason, int(time.time()), sid))

        # Repeat unlink even on replay in case old ciphertext was copied back.
        # The first transaction must commit before any filesystem side effect.
        portable.remove(self.directory, sid)
        with self._tx() as db:
            db.execute("UPDATE snapshots SET removed_at=? WHERE sid=? AND removed_at IS NULL",
                       (int(time.time()), sid))
            return dict(db.execute(f"SELECT {_RECEIPT} FROM snapshots WHERE sid=?", (sid,)).fetchone())

    def discard_pending(self, sid, binding):
        """Only the sole writer of this snapshot can abandon its registration."""
        _validate(sid,binding)
        with self._tx() as db:
            row = db.execute("SELECT binding FROM snapshots WHERE sid=?", (sid,)).fetchone()
        if row is None:
            portable.remove(self.directory,sid)
        elif row[0] != binding or not self.verify(self.destroy(sid,binding,"orphan")):
            raise PermissionError("registration disposal unverified")

    def reconcile(self, live):
        """Only under the controller's exclusive lock, before any worker starts."""
        import re
        with self._tx() as db:
            rows = db.execute("SELECT sid,binding,secret IS NULL AS dead FROM snapshots").fetchall()
        known = set()
        for row in rows:
            sid = row['sid']
            known.add(sid)
            if sid not in live or row['dead']:
                self.destroy(sid,row['binding'],'orphan')
        for entry in self.directory.iterdir():
            if entry.is_symlink() or not entry.is_file():
                continue
            if re.fullmatch(r"[a-f0-9]{32}\.sleep",entry.name) and entry.stem not in known:
                portable.remove(self.directory,entry.stem)
            elif re.fullmatch(r"\.sleep-[a-z0-9_]{8}",entry.name):
                entry.unlink()
                portable._sync(self.directory)

    def sweep(self, now):
        if not _number(now):
            raise ValueError("invalid checkpoint time")
        with self._tx() as db:
            db.execute("""UPDATE snapshots SET secret=NULL,reason='expired',revoked_at=?
                          WHERE expires<=? AND secret IS NOT NULL""", (now, now))
            pending = db.execute("""SELECT sid,binding,reason FROM snapshots
                                    WHERE secret IS NULL AND removed_at IS NULL""").fetchall()
        receipts, error = [], None
        for row in pending:
            try:
                receipts.append(self.destroy(*row))
            except OSError as exc:
                error = error or exc
        if error:
            raise error
        return receipts

    def verify(self, receipt):
        """Compare an untrusted receipt with committed disposal and current file absence."""
        if type(receipt) is not dict or type(receipt.get("sid")) is not str:
            return False
        sid = receipt["sid"]
        with self._tx() as db:
            row = db.execute(f"""SELECT {_RECEIPT} FROM snapshots WHERE sid=?
                                 AND secret IS NULL AND removed_at IS NOT NULL""", (sid,)).fetchone()
        if not row or dict(row) != receipt or any(type(receipt[k]) != type(row[k]) for k in row.keys()):
            return False
        try:
            portable._path(self.directory, sid).lstat()
        except FileNotFoundError:
            return True
        return False
