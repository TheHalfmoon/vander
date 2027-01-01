"""Offline VM credential erasure. Maintain one external ledger per recovery domain."""
import argparse
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time


def require(condition, message):
    if not condition:
        raise ValueError(message)


def initialize(path):
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    seed = secrets.token_hex(32)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE origin(id INTEGER PRIMARY KEY CHECK(id=1), seed TEXT NOT NULL);
            CREATE TABLE tombstones(n INTEGER PRIMARY KEY, credential TEXT UNIQUE NOT NULL,
                                    happened INTEGER NOT NULL);
            CREATE TABLE recoveries(n INTEGER PRIMARY KEY, happened INTEGER NOT NULL,
                                    backup TEXT NOT NULL, head TEXT NOT NULL, applied INTEGER NOT NULL);
        """)
        for table in ("origin", "tombstones", "recoveries"):
            for action in ("UPDATE", "DELETE"):
                db.execute(f"""CREATE TRIGGER lock_{table}_{action} BEFORE {action} ON {table}
                               BEGIN SELECT RAISE(ABORT,'immutable'); END""")
        db.execute("INSERT INTO origin VALUES(1,?)", (seed,))
    return _origin(seed)


def _origin(seed):
    require(type(seed) is str and len(seed) == 64 and all(x in "0123456789abcdef" for x in seed),
            "Invalid deletion seed")
    return hashlib.sha256(b"vander-deletion-origin-v1:" + seed.encode("ascii")).hexdigest()


def _head(db):
    seed, = db.execute("SELECT seed FROM authority.origin WHERE id=1").fetchone()
    head = _origin(seed)
    for i, row in enumerate(db.execute(
            "SELECT n,credential,happened FROM authority.tombstones ORDER BY n"), 1):
        require(row[0] == i, "Deletion sequence gap")
        head = hashlib.sha256(json.dumps([head, *row], separators=(",", ":")).encode()).hexdigest()
    return head


@contextmanager
def _locked(path, expected, cell=None):
    require(path.is_file() and not path.is_symlink(), "Missing deletion ledger")
    uri = path.resolve().as_uri() + "?mode=rw"
    # SQLite super-journal commits a deletion and its tombstone together.
    with closing(sqlite3.connect(cell.resolve().as_uri()+"?mode=rw" if cell else ":memory:",
                                 uri=True)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("ATTACH DATABASE ? AS authority", (uri,))
        for schema in ("main", "authority") if cell else ("authority",):
            require(db.execute(f"PRAGMA {schema}.journal_mode").fetchone() == ("delete",),
                    "Require durable rollback journal")
            db.execute(f"PRAGMA {schema}.synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        require(db.execute("PRAGMA authority.integrity_check").fetchall() == [("ok",)],
                "Damaged deletion ledger")
        require(_head(db) == expected, "Deletion head mismatch")
        yield db


def _audit(db, action, resource):
    event = secrets.token_hex(16)
    db.execute("INSERT INTO audit VALUES(?,?,'operator',?,?)",
               (event, int(time.time()), action, resource))
    db.execute("INSERT INTO outbox(event) VALUES(?)", (event,))


def _redact(db, credential):
    marker = "erased/" + credential
    return db.execute("""UPDATE credentials SET digest=?
                         WHERE id=? AND revoked=1 AND digest!=?""",
                      (marker, credential, marker)).rowcount


def erase(cell, path, head, credential):
    from distribution.manage import validate_db
    require(cell.is_file() and not cell.is_symlink() and not cell.samefile(path), "Invalid cell")
    with _locked(path, head, cell) as db:
        validate_db(db, vm=True)
        require(db.execute("SELECT revoked FROM credentials WHERE id=?",
                           (credential,)).fetchone() == (1,), "Unknown or active credential")
        db.execute("PRAGMA main.secure_delete=ON")
        inserted = db.execute("""INSERT INTO authority.tombstones(credential,happened)
                                  VALUES(?,?) ON CONFLICT(credential) DO NOTHING""",
                              (credential, int(time.time()))).rowcount
        if _redact(db, credential) or inserted:
            _audit(db, "erase-credential", credential)
        validate_db(db, vm=True)
        return _head(db)


@contextmanager
def recovery(path, head, backup):
    """Hold the writer lock through publication. Audit the candidate before linking."""
    with _locked(path, head) as ledger:
        def replay(db):
            db.execute("PRAGMA secure_delete=ON")
            with db:
                count = sum(_redact(db, key) for key, in ledger.execute(
                    "SELECT credential FROM authority.tombstones ORDER BY n"))
                _audit(db, "restore-vm", f"{backup}/{head}/{count}")
            ledger.execute("""INSERT INTO authority.recoveries(happened,backup,head,applied)
                              VALUES(?,?,?,?)""", (int(time.time()), backup, head, count))
        yield replay


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize a new VM deletion ledger")
    parser.add_argument("ledger", type=Path)
    print(initialize(parser.parse_args().ledger))
