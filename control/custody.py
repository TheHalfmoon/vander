"""Opt-in split custody for a single trusted persistent-sleep cell."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from lab import portable
from .vault import Vault, _SCHEMA, _number, _validate

_KEYS = """CREATE TABLE envelopes(
    sid TEXT PRIMARY KEY NOT NULL,
    fingerprint BLOB NOT NULL UNIQUE,
    wrapped BLOB CHECK(wrapped IS NULL OR length(wrapped)=60))"""


def _separate(*dirs):
    for left in dirs:
        for right in dirs:
            if left is not right and (left == right or left in right.parents):
                raise PermissionError("separate custody directories required")
    if len(set(dirs)) != len(dirs):
        raise PermissionError("separate custody directories required")


def _private(path):
    portable._directory(path.parent)
    st = path.lstat()
    if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
            or st.st_nlink != 1 or st.st_mode & 0o077):
        raise PermissionError("private custody file required")


def enroll(keys, witness):
    """Create a new empty pair once. Never enroll over an existing registry."""
    keys, witness = map(portable._directory, (keys, witness))
    _separate(keys, witness)
    identity = os.urandom(32).hex()
    for parent, name, schema in ((keys, "keys.sqlite", _KEYS),
                                 (witness, "witness.sqlite", _SCHEMA)):
        path = parent / name
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
        with closing(sqlite3.connect(path.as_uri()+"?mode=rw", uri=True)) as db, db:
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=EXTRA")
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE enrollment(identity TEXT NOT NULL)")
            db.execute("INSERT INTO enrollment VALUES (?)", (identity,))
            db.execute(schema)
            if parent == witness:
                db.execute("CREATE TABLE revoked(seq INTEGER PRIMARY KEY, sid TEXT UNIQUE NOT NULL)")
        portable._sync(parent)
    return identity


class Custodian(Vault):
    """Witness keeps a fresh wrapping key per row. Backups of keys.sqlite hold ciphertext only."""

    def __init__(self, directory, keys, witness, identity, trusted_head=None):
        self.directory, keys, witness = map(portable._directory, (directory, keys, witness))
        _separate(self.directory, keys, witness)
        self.path = witness / "witness.sqlite"
        self.keys = keys / "keys.sqlite"
        if type(identity) is not str or not re.fullmatch("[0-9a-f]{64}", identity):
            raise ValueError("invalid custody identity")
        self.identity = identity
        self.trusted_head = trusted_head
        with self._tx():
            pass

    def _check_history(self, db):
        """Recompute the immutable revocation prefix. Receipt completion can follow later."""
        head = hashlib.sha256(b"vander.revocations.v1\0" + self.identity.encode()).hexdigest()
        found = self.trusted_head is None or self.trusted_head == head
        rows = db.execute("""SELECT r.seq,r.sid,s.binding,s.expires,s.size,s.reason,s.revoked_at
            FROM main.revoked r LEFT JOIN main.snapshots s USING(sid) ORDER BY r.seq""")
        for i, row in enumerate(rows,1):
            if i != row[0] or row[-1] is None:
                raise PermissionError("invalid revocation history")
            raw = json.dumps(list(row),separators=(",",":")).encode("ascii")
            head = hashlib.sha256(bytes.fromhex(head) + raw).hexdigest()
            found |= self.trusted_head == head
        if not found:
            raise PermissionError("missing trusted revocation prefix")
        return head

    def bind_cell(self):
        """Only one canonical controller path can reconcile this enrollment."""
        name = hashlib.sha256(os.fsencode(self.directory)).hexdigest()
        with self._tx() as db:
            db.execute("CREATE TABLE IF NOT EXISTS main.cell(id INTEGER PRIMARY KEY CHECK(id=1), path TEXT NOT NULL)")
            prior = db.execute("SELECT path FROM main.cell WHERE id=1").fetchone()
            if not prior:
                if db.execute("SELECT 1 FROM main.snapshots LIMIT 1").fetchone():
                    raise PermissionError("unenrolled controller")
                db.execute("INSERT INTO main.cell VALUES(1,?)",(name,))
            elif prior[0] != name:
                raise PermissionError("wrong controller")

    def checkpoint(self):
        """Retain each updated head outside both stores under trusted custody."""
        with self._tx() as db:
            return self._check_history(db)

    @contextmanager
    def _tx(self):
        # SQLite's rollback super-journal commits both on-disk databases as one.
        # No WAL, in-memory database, implicit database creation or fallback.
        portable._directory(self.directory)
        _private(self.path)
        _private(self.keys)
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=rw", uri=True)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("ATTACH DATABASE ? AS sealed", (self.keys.as_uri()+"?mode=rw",))
            for schema in ("main", "sealed"):
                if db.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0] != "delete":
                    raise PermissionError("unsafe custody journal mode")
                db.execute(f"PRAGMA {schema}.synchronous=EXTRA")
                db.execute(f"PRAGMA {schema}.secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            for schema in ("main", "sealed"):
                rows = db.execute(f"SELECT identity FROM {schema}.enrollment").fetchall()
                if len(rows) != 1 or rows[0][0] != self.identity:
                    raise PermissionError("wrong custody domain")
            if db.execute("SELECT 1 FROM main.sqlite_schema WHERE type='table' AND name='cell'").fetchone():
                binding = db.execute("SELECT path FROM main.cell WHERE id=1").fetchone()
                if not binding or binding[0] != hashlib.sha256(os.fsencode(self.directory)).hexdigest():
                    raise PermissionError("wrong controller")
            # Reject a rolled-back witness. A backed-up envelope cannot override
            # a tombstone and a stale witness cannot revive an erased envelope.
            if db.execute("""SELECT 1 FROM sealed.envelopes e LEFT JOIN main.snapshots s USING(sid)
                WHERE s.sid IS NULL OR s.fingerprint != e.fingerprint
                OR (e.wrapped IS NULL AND s.secret IS NOT NULL) LIMIT 1""").fetchone():
                raise PermissionError("custody history mismatch")
            if db.execute("""SELECT 1 FROM main.snapshots s LEFT JOIN sealed.envelopes e USING(sid)
                WHERE s.secret IS NOT NULL AND e.sid IS NULL LIMIT 1""").fetchone():
                raise PermissionError("missing live envelope")
            if db.execute("""SELECT 1 FROM main.snapshots s LEFT JOIN main.revoked r USING(sid)
                WHERE s.secret IS NULL AND r.sid IS NULL LIMIT 1""").fetchone():
                raise PermissionError("missing revocation history")
            self._check_history(db)
            yield db
            db.execute("""INSERT INTO main.revoked(sid)
                          SELECT sid FROM main.snapshots WHERE secret IS NULL
                          AND sid NOT IN (SELECT sid FROM main.revoked) ORDER BY sid""")
            db.execute("""UPDATE sealed.envelopes SET wrapped=NULL WHERE wrapped IS NOT NULL
                          AND sid IN (SELECT sid FROM main.snapshots WHERE secret IS NULL)""")

    def _aad(self, sid, binding):
        return b"vander.custody.v1\0" + (self.identity + sid + binding).encode("ascii")

    def register(self, sid, key, binding, expires, size):
        if (not _number(expires) or expires != _validate(sid, binding)
                or type(key) is not bytes or len(key) != 32 or not _number(size) or not size):
            raise ValueError("invalid checkpoint registration")
        wrapping = AESGCM.generate_key(bit_length=256)
        nonce = os.urandom(12)
        wrapped = nonce + AESGCM(wrapping).encrypt(nonce, key, self._aad(sid, binding))
        fingerprint = hashlib.sha256(key).digest()
        with self._tx() as db:
            db.execute("""INSERT INTO main.snapshots(sid,binding,expires,size,fingerprint,secret)
                       VALUES (?,?,?,?,?,?)""", (sid,binding,expires,size,fingerprint,wrapping))
            db.execute("INSERT INTO sealed.envelopes VALUES (?,?,?)", (sid,fingerprint,wrapped))

    def authorize(self, sid, binding, now):
        expires = _validate(sid, binding)
        if not _number(now):
            raise ValueError("invalid checkpoint time")
        with self._tx() as db:
            row = db.execute("""SELECT s.secret,e.wrapped,e.fingerprint
                FROM main.snapshots s JOIN sealed.envelopes e USING(sid)
                WHERE s.sid=? AND s.binding=? AND s.expires=? AND s.secret IS NOT NULL""",
                (sid,binding,expires)).fetchone()
            if row and now < expires:
                wrapped = row["wrapped"]
                key = AESGCM(row["secret"]).decrypt(wrapped[:12], wrapped[12:], self._aad(sid,binding))
                if hashlib.sha256(key).digest() != row["fingerprint"]:
                    raise PermissionError("checkpoint fingerprint mismatch")
                return key
            if row:
                db.execute("""UPDATE main.snapshots SET secret=NULL,reason='expired',revoked_at=?
                              WHERE sid=?""", (now,sid))
        raise PermissionError("checkpoint unavailable")


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description="Enroll one fresh split-custody cell")
    cli.add_argument("keys", type=Path)
    cli.add_argument("witness", type=Path)
    cli.add_argument("--checkpoint", nargs=2, metavar=("IMAGES", "IDENTITY"))
    args = cli.parse_args()
    if args.checkpoint:
        images, identity = args.checkpoint
        print(Custodian(images,args.keys,args.witness,identity,os.getenv("VANDER_CUSTODY_HEAD")).checkpoint())
    else:
        print(enroll(args.keys, args.witness))
