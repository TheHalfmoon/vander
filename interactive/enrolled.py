"""Single-use clip for two locally enrolled MFA identities, one trusted recorder."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import threading

from control import owners
from control.store import digest
from .recording import Recording
from .session import Session


def require(ok):
    if not ok:
        raise PermissionError("recording unavailable")


def fingerprint(record):
    return hashlib.sha256(json.dumps(record, separators=(",", ":")).encode()).hexdigest()


def member(service, db, credential):
    row = db.execute("""SELECT c.id AS kid, c.task, t.org, t.project, b.member, c.expires
        FROM credentials c JOIN bindings b ON c.id=b.credential
        JOIN tasks t ON t.project=b.project AND c.task=t.id
        JOIN members m ON m.project=t.project AND m.member=b.member
        WHERE c.id=? AND c.revoked=0 AND c.scopes='owner-mfa' AND m.role='owner'
          AND c.expires>?""", (credential, int(service.clock()))).fetchone()
    return dict(row) if row and owners.enrolled(db, row["project"]) else None


def authenticate(service, db, token):
    require(type(token) is str and token.isascii() and len(token) == 43)
    row = db.execute("SELECT id FROM credentials WHERE digest=?", (digest(token),)).fetchone()
    require(row)
    result = member(service, db, row["id"])
    require(result)
    return result


def attach(db, keys):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("ATTACH DATABASE ? AS custody", (str(keys),))
    for schema in ("main", "custody"):
        require(db.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0] == "delete")
        require(db.execute(f"PRAGMA {schema}.synchronous").fetchone()[0] >= 2)
        db.execute(f"PRAGMA {schema}.secure_delete=ON")


def authorized(db, ref):
    events = db.execute("""SELECT action FROM audit WHERE actor='recordings'
        AND resource=? AND action IN ('clip-consent','clip-withdrawn','clip-erased') ORDER BY rowid""",
                        (ref,)).fetchall()
    return [row[0] for row in events] == ["clip-consent"]


class Clip:
    """Use a new media file and key file per consent. Never include custody in media backups."""
    def __init__(self, service, media, keys):
        self.service = service
        self.media, self.keys = Path(media).resolve(), Path(keys).resolve()
        require(not service.path.startswith(("postgres://", "postgresql://")))
        require(len({self.media, self.keys, Path(service.path).resolve()}) == 3)
        require(self.keys.parent != self.media.parent)
        self.lock = threading.RLock()
        self.store = self.gate = None

    def enroll(self, owner_token, viewer_id, source, page, seconds):
        """Owner explicitly authorizes this enrolled credential and exact source."""
        require(source in ("guest","browser") and type(seconds) is int and 1 <= seconds <= 120)
        with self.lock, self.service.tx() as db:
            require(self.store is None)
            owner = authenticate(self.service, db, owner_token)
            viewer = member(self.service, db, viewer_id)
            require(viewer and owner["task"] == viewer["task"] and owner["member"] != viewer["member"])
            start = int(self.service.clock())
            deadline = min(start+seconds, viewer["expires"], owner["expires"])
            require(start < deadline)
            data = dict(owner=owner, viewer=viewer, source=source, start=start, deadline=deadline)
            for path in (self.keys, self.media):
                os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            attach(db, self.keys)
            key = secrets.token_bytes(32)
            self.ref = fingerprint([data, hashlib.sha256(key).hexdigest()])
            db.execute("CREATE TABLE custody.clip(ref TEXT PRIMARY KEY, binding TEXT, secret BLOB)")
            db.execute("INSERT INTO custody.clip VALUES(?,?,?)", (self.ref, json.dumps(data), key))
            self.service.audit(db, "recordings", "clip-consent", self.ref)
            self.service.audit(db, fingerprint(owner)+"/"+str(deadline), "clip-binding", self.ref)
            self._open(data, key)
            self.page = page
            self.gate = Session(self.ref, owner["member"], archive=self.store)
            return self.gate.invite(self.ref, owner["member"], viewer["member"],
                                    scopes=("capture", "record", "persist"), seconds=deadline-start)

    def _open(self, data, key):
        self.data = data
        self.store = Recording(self.media, key, self.ref, data["owner"]["member"], data["source"],
                               retention=data["deadline"]-data["start"], clock=self.service.clock)

    def reopen(self, ref):
        """No viewer handle or acquisition authority survives an interruption."""
        with self.lock, self.service.tx() as db:
            require(self.store is None and self.keys.is_file() and self.media.is_file())
            require(authorized(db, ref))
            attach(db, self.keys)
            row = db.execute("SELECT binding, secret FROM custody.clip WHERE ref=?", (ref,)).fetchone()
            require(row and row["secret"])
            data = json.loads(row["binding"])
            key = row["secret"]
            require(fingerprint([data, hashlib.sha256(key).hexdigest()]) == ref)
            self.ref = ref
            self._open(data, key)
        require(self.sweep())

    def _live(self, db):
        data = self.data
        return (self.keys.is_file() and authorized(db, self.ref)
                and data["start"] <= self.service.clock() < data["deadline"]
                and all(member(self.service, db, data[k]["kid"]) == data[k] for k in ("owner","viewer"))
                and self.store.sweep())

    def _fence(self, db):
        # Persist withdrawal even when the key store is offline.
        if authorized(db, self.ref):
            self.service.audit(db, "recordings", "clip-withdrawn", self.ref)

    def finish_erasure(self, ref):
        """Retry after a custody outage, including after process restart."""
        with self.lock, self.service.tx() as db:
            rows = db.execute("""SELECT action FROM audit WHERE actor='recordings'
                AND resource=? AND action IN ('clip-withdrawn','clip-erased') ORDER BY rowid""",
                              (ref,)).fetchall()
            require(rows and rows[0][0] == "clip-withdrawn")
            require(self.keys.is_file())
            attach(db, self.keys)
            require(db.execute("UPDATE custody.clip SET secret=NULL WHERE ref=?", (ref,)).rowcount == 1)
            if len(rows) == 1:
                self.service.audit(db, "recordings", "clip-erased", ref)

    def _purge(self):
        try:
            if self.gate:
                self.gate.revoke(self.ref, self.data["owner"]["member"], close=True)
            self.store.delete(self.ref, self.data["owner"]["member"])
        finally:
            self.close()
            self.finish_erasure(self.ref)

    def sweep(self):
        with self.lock:
            if not self.store:
                return False
            with self.service.tx() as db:
                if self._live(db):
                    return True
                self._fence(db)
            self._purge()
            return False

    @contextmanager
    def watching(self):
        stop = threading.Event()
        errors = []
        def watch():
            try:
                while not stop.wait(.1) and self.sweep():
                    pass
            except Exception as exc:
                errors.append(exc)
                self.close()
        worker = threading.Thread(target=watch)
        worker.start()
        try:
            yield self
        finally:
            stop.set()
            worker.join()
            if errors:
                raise RuntimeError("retention sweep failed") from errors[0]

    @contextmanager
    def _access(self, role, token, action):
        with self.lock:
            require(self.sweep())
            with self.service.tx() as db:
                require(self._live(db) and authenticate(self.service, db, token) == self.data[role])
                yield self.data[role]["member"]
                require(self._live(db))
                self.service.audit(db, "recordings", "clip-"+action, self.ref)

    def join(self, token, invitation):
        with self._access("viewer", token, "join") as viewer:
            require(self.gate)
            return self.gate.exchange(self.ref, viewer, invitation)

    def record(self, token, handle, enabled):
        with self._access("viewer", token, "record" if enabled else "pause") as viewer:
            require(self.gate)
            self.gate.set_recording(self.ref, viewer, handle, enabled)

    def frame(self, token, handle):
        with self._access("viewer", token, "capture-start") as viewer:
            require(self.gate)
            self.gate._check(self.ref, viewer, handle, "capture")
            version = self.gate.record_version
            page = self.page
        image = page.screenshot()
        with self._access("viewer", token, "capture") as viewer:
            require(self.gate and self.gate.record_version == version)
            return self.gate.frame(self.ref, viewer, handle, lambda: image, screenshot=True)

    def playback(self, token, handle):
        with self._access("viewer", token, "playback") as viewer:
            require(self.gate)
            return self.gate.playback(self.ref, viewer, handle)

    def recover(self, token):
        with self._access("owner", token, "recover") as owner:
            require(self.gate is None)
            return self.store.recover(self.ref, owner)

    def retire(self, ref, *, owner_token=None):
        """Detached withdrawal or expiry even when the media archive is missing."""
        with self.lock:
            require(self.store is None)
            with self.service.tx() as db:
                row = db.execute("SELECT actor FROM audit WHERE action='clip-binding' AND resource=?",
                                 (ref,)).fetchone()
                require(row and authorized(db, ref))
                owner_hash, expiry = row[0].split("/")
                if owner_token is None:
                    require(int(self.service.clock()) >= int(expiry))
                else:
                    require(fingerprint(authenticate(self.service,db,owner_token)) == owner_hash)
                self.service.audit(db,"recordings","clip-withdrawn",ref)
            self.finish_erasure(ref)

    def withdraw(self, token):
        with self.lock:
            require(self.store)
            with self.service.tx() as db:
                owner = authenticate(self.service, db, token)
                require(owner == self.data["owner"])
                self._fence(db)
            self._purge()

    def close(self):
        """Detach on interruption, preserving only owner recovery until expiry."""
        with self.lock:
            if self.store:
                self.store.close()
                self.store = self.gate = self.page = None
