"""Supervisor-owned, single-host linux-dev usage journal. See engineering/v7/intervals.md."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .evidence import body
from .store import need


DOMAIN = b"vander.linux-dev.interval.v1\0"
SECOND = 10**9


def _public(key):
    return key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def _head(sequence, payload):
    return dict(sequence=sequence, digest=hashlib.sha256(DOMAIN + payload).hexdigest())


@contextmanager
def _transaction(path, write=False):
    # A file-backed main DB and rollback journals permit SQLite to atomically
    # commit both files using a super-journal. Never silently create either.
    uri = Path(path).absolute().as_uri()
    with closing(sqlite3.connect(uri + "?mode=rw", uri=True, isolation_level=None)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("ATTACH DATABASE ? AS pin", (uri + ".head?mode=rw",))
        for schema in ("main", "pin"):
            need(db.execute(f"PRAGMA {schema}.journal_mode").fetchone() == ("delete",),
                 409, "INTERVAL_JOURNAL")
            db.execute(f"PRAGMA {schema}.synchronous=EXTRA")
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db


def create(path, key):
    """Provision once with a fresh private key dedicated to this journal."""
    root = _public(key)
    for name in (path, os.fspath(path) + ".head"):
        os.close(os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with _transaction(path, True) as db:
        db.execute("CREATE TABLE main.events(seq INTEGER PRIMARY KEY, payload BLOB, signature BLOB)")
        db.execute("CREATE TABLE pin.anchor(id INTEGER PRIMARY KEY CHECK(id=1), tip BLOB)")
        db.execute("INSERT INTO pin.anchor VALUES(1,?)", (body(_head(0, root)),))
    return root


def _integer(value, minimum=0, maximum=2**63-1):
    return type(value) is int and minimum <= value <= maximum


def _check_usage(row, recorded, operations, leases, last_end):
    need(set(row) == {"binding", "stats", "storage", "started_ns", "ended_ns", "boot"},
         409, "INTERVAL_FORMAT")
    binding, stats = row["binding"], row["stats"]
    need(type(binding) is dict and set(binding) == {"operation", "lease", "task", "box", "deadline", "issued"}
         and all(type(x) is str and 0 < len(x) <= 256 for x in
                 (binding["operation"], binding["lease"], binding["task"], binding["box"], row["boot"]))
         and _integer(binding["deadline"], 1) and _integer(binding["issued"], 1)
         and 4 <= binding["deadline"] - binding["issued"] <= 33, 409, "INTERVAL_BINDING")
    op, lease, box = binding["operation"], binding["lease"], binding["box"]
    need(op not in operations and lease not in leases, 409, "INTERVAL_REPLAY")
    start, end = row["started_ns"], row["ended_ns"]
    need(_integer(start, 1) and _integer(end, 1)
         and max(binding["issued"] * SECOND, last_end.get(box, 0)) <= start < end <= recorded < binding["deadline"] * SECOND,
         409, "INTERVAL_WINDOW")
    need(type(stats) is dict and set(stats) == {"cpu_us", "peak_kib", "wall_us", "exit_code"}
         and _integer(stats["exit_code"]) and stats["exit_code"] in (0, 65, 124)
         and _integer(stats["cpu_us"], 0, 10**9) and _integer(stats["peak_kib"], 1, 10**9)
         and _integer(stats["wall_us"], 1, 10**9)
         and abs(end - start - stats["wall_us"] * 1000) <= 5_000_000
         and _integer(row["storage"]), 409, "INTERVAL_STATS")
    operations.add(op)
    leases.add(lease)
    last_end[box] = end


def _authenticate(public, signature, message):
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, message)
    except (InvalidSignature, ValueError, TypeError):
        need(False, 403, "INTERVAL_SIGNATURE")


class _History:
    def __init__(self, db, root):
        need(type(root) is bytes and len(root) == 32, 403, "INTERVAL_ROOT")
        self.tip = _head(0, root)
        self.active = root
        self.keys = {root}
        self.recorded = 0
        self.rows = []
        self.operations = set()
        self.leases = set()
        self.last_end = {}
        for seq, payload, signature in db.execute("SELECT * FROM main.events ORDER BY seq"):
            need(type(payload) is bytes and type(signature) is bytes, 409, "INTERVAL_FORMAT")
            _authenticate(self.active, signature, DOMAIN + payload)
            event = json.loads(payload)
            need(body(event) == payload, 409, "INTERVAL_FORMAT")
            self.apply(seq, event)
            self.tip = _head(seq, payload + signature)
        need(db.execute("SELECT id,tip FROM pin.anchor").fetchall() == [(1, body(self.tip))],
             409, "INTERVAL_ANCHOR")

    def apply(self, seq, event):
        need(type(event) is dict and set(event) == {"sequence", "previous", "recorded_ns", "kind", "data"}
             and _integer(event["sequence"]) and seq == event["sequence"] == self.tip["sequence"] + 1
             and event["previous"] == self.tip["digest"], 409, "INTERVAL_CHAIN")
        recorded, data = event["recorded_ns"], event["data"]
        need(_integer(recorded, 1) and recorded >= self.recorded and type(data) is dict,
             409, "INTERVAL_CLOCK")
        self.recorded = recorded
        if event["kind"] == "rotate":
            need(set(data) == {"public", "proof"}, 409, "INTERVAL_ROTATION")
            public = bytes.fromhex(data["public"])
            need(public not in self.keys, 409, "INTERVAL_RETIRED")
            _authenticate(public, bytes.fromhex(data["proof"]),
                          DOMAIN + b"activate\0" + body(self.tip))
            self.keys.add(public)
            self.active = public
        else:
            need(event["kind"] == "usage", 409, "INTERVAL_KIND")
            _check_usage(data, recorded, self.operations, self.leases, self.last_end)
            self.rows.append(dict(data, sequence=seq))


def _write(path, root, key, kind, data):
    with _transaction(path, True) as db:
        history = _History(db, root)
        need(_public(key) == history.active, 403, "INTERVAL_KEY")
        if kind == "rotate":
            proof = data.sign(DOMAIN + b"activate\0" + body(history.tip))
            data = dict(public=_public(data).hex(), proof=proof.hex())
        seq = history.tip["sequence"] + 1
        event = dict(sequence=seq, previous=history.tip["digest"], recorded_ns=time.time_ns(),
                     kind=kind, data=data)
        payload = body(event)
        history.apply(seq, json.loads(payload))
        signature = key.sign(DOMAIN + payload)
        tip = _head(seq, payload + signature)
        db.execute("INSERT INTO main.events VALUES(?,?,?)", (seq, payload, signature))
        db.execute("UPDATE pin.anchor SET tip=? WHERE id=1", (body(tip),))
    return tip


def append(path, root, key, binding, stats, storage, started_ns, ended_ns, boot):
    return _write(path, root, key, "usage", dict(binding=binding, stats=stats, storage=storage,
                  started_ns=started_ns, ended_ns=ended_ns, boot=boot))


def rotate(path, root, key, new_key):
    """Old signer authorizes the replacement, which proves possession."""
    return _write(path, root, key, "rotate", new_key)


def recover(path, root):
    """Resolve a lost response using the operator's trusted local checkpoint."""
    with _transaction(path) as db:
        return _History(db, root).tip


def verify(path, root, checkpoint):
    """Revalidate every event and require the exact externally retained tip."""
    with _transaction(path) as db:
        history = _History(db, root)
        need(body(checkpoint) == body(history.tip), 409, "INTERVAL_CHECKPOINT")
        return history.rows
