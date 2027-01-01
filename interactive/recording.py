"""Private SQLite recording for one Session. One service per database."""
import json
import math
import secrets
import sqlite3
import threading
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Recording:
    def __init__(self, path, key, tenant, owner, source, *, retention=60, clock=time.time):
        if (not tenant or not owner or source not in ("browser", "guest")
                or type(retention) is not int or not 1 <= retention <= 300
                or type(key) is not bytes or len(key) != 32):
            raise ValueError("invalid recording configuration")
        self.identity = tenant, owner, source
        self.clock, self.retention = clock, retention
        self.cipher = AESGCM(key)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        try:
            with self.db as db:
                db.executescript("""
                    PRAGMA secure_delete=ON;
                    PRAGMA synchronous=FULL;
                    CREATE TABLE IF NOT EXISTS binding(tenant TEXT, owner TEXT, source TEXT);
                    CREATE TABLE IF NOT EXISTS clip(id TEXT PRIMARY KEY, deadline REAL,
                                                    state TEXT, seq INTEGER);
                    CREATE TABLE IF NOT EXISTS frames(seq INTEGER PRIMARY KEY, data BLOB);
                    CREATE TABLE IF NOT EXISTS history(at REAL, id TEXT, action TEXT);
                """)
                db.execute("BEGIN IMMEDIATE")
                binding = db.execute("SELECT * FROM binding").fetchone()
                if binding is None:
                    db.execute("INSERT INTO binding VALUES(?,?,?)", self.identity)
                elif binding != self.identity:
                    raise PermissionError("wrong recording identity")
                clip = self._current()
                if clip and clip[2] != "interrupted":
                    db.execute("UPDATE clip SET state='interrupted'")
                    self._log(clip[0], "interrupted")
        except Exception:
            self.db.close()
            raise

    def close(self):
        with self.lock:
            self.db.close()

    def _log(self, cid, event):
        self.db.execute("INSERT INTO history VALUES(?,?,?)", (self.clock(), cid, event))

    def _erase(self, cid, event):
        self.db.execute("DELETE FROM frames")
        self.db.execute("DELETE FROM clip")
        self._log(cid, event)

    def _current(self):
        row = self.db.execute("SELECT * FROM clip").fetchone()
        now = self.clock()
        if row and (not math.isfinite(now) or now >= row[1] or row[1]-now > self.retention):
            self._erase(row[0], "expired")
            return None
        return row

    def sweep(self):
        with self.lock, self.db:
            return self._current() is not None

    def _consent(self, seconds):
        with self.lock, self.db:
            if self._current():
                raise PermissionError("previous recording still present")
            cid = secrets.token_hex(16)
            deadline = self.clock() + min(seconds, self.retention)
            if not math.isfinite(deadline):
                raise ValueError("invalid clock")
            self.db.execute("INSERT INTO clip VALUES(?,?,'ready',0)", (cid, deadline))
            self._log(cid, "consent")
            return cid

    def _change(self, cid, enabled):
        with self.lock, self.db:
            row = self._current()
            if row and row[0] == cid and row[2] != "interrupted":
                state = "recording" if enabled else "paused"
                self.db.execute("UPDATE clip SET state=?", (state,))
                self._log(cid, state)
                return
        raise PermissionError("recording inactive")

    def _aad(self, cid, deadline, seq):
        return json.dumps([*self.identity, cid, deadline, seq]).encode()

    def _append(self, cid, png):
        with self.lock, self.db:
            row = self._current()
            if row and row[0] == cid and row[2] == "recording":
                seq = row[3]+1
                nonce = secrets.token_bytes(12)
                data = nonce + self.cipher.encrypt(nonce, png, self._aad(cid, row[1], seq))
                self.db.execute("INSERT INTO frames VALUES(?,?)", (seq, data))
                self.db.execute("DELETE FROM frames WHERE seq<=?", (seq-16,))
                self.db.execute("UPDATE clip SET seq=?", (seq,))
                return seq
        raise PermissionError("recording inactive")

    def _read(self, cid=None):
        with self.lock, self.db:
            row = self._current()
            if row and (row[2] == "interrupted" if cid is None else
                        row[0] == cid and row[2] != "interrupted"):
                frames = []
                first = max(1, row[3]-15)
                for seq, data in self.db.execute("SELECT * FROM frames ORDER BY seq"):
                    if seq != first + len(frames):
                        raise PermissionError("missing frame")
                    try:
                        aad = self._aad(row[0], row[1], seq)
                        frames.append(self.cipher.decrypt(data[:12], data[12:], aad))
                    except (InvalidTag, ValueError, TypeError) as exc:
                        raise PermissionError("invalid recording") from exc
                if len(frames) != min(row[3], 16):
                    raise PermissionError("incomplete recording")
                if self._current():
                    self._log(row[0], "recover" if cid is None else "playback")
                    return tuple(frames)
        raise PermissionError("recording unavailable")

    def _owner(self, tenant, actor):
        if self.identity[:2] != (tenant, actor):
            raise PermissionError("owner required")

    def recover(self, tenant, actor):
        self._owner(tenant, actor)
        return self._read()

    def delete(self, tenant, actor, reason="delete"):
        self._owner(tenant, actor)
        with self.lock, self.db:
            row = self._current()
            if row:
                self._erase(row[0], reason)

    def history(self, tenant, actor):
        self._owner(tenant, actor)
        with self.lock:
            return self.db.execute("SELECT * FROM history ORDER BY rowid").fetchall()
