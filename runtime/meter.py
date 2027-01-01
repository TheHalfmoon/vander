"""Host-side measurement primitives. Caller owns a single supervisor per sandbox."""
from pathlib import Path
import sqlite3
import threading
import time


def read_cpu(scope):
    fields = {}
    for line in (Path(scope) / "cpu.stat").read_text("ascii").splitlines():
        k, value = line.split()
        if k in fields or not value.isdecimal():
            raise ValueError("bad counter")
        fields[k] = int(value)
    if "usage_usec" not in fields:
        raise ValueError("missing usage counter")
    return fields["usage_usec"]


class Window:
    """Durable one-grant window. No in-place renewal, fail closed on restart."""

    def __init__(self, file, stop, clock=time.monotonic_ns):
        self.stop = stop
        self.clock = clock
        self.db = sqlite3.connect(file, timeout=0.1)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS grants(
              box TEXT, boot TEXT, epoch INTEGER, seq INTEGER, start INTEGER,
              state TEXT, PRIMARY KEY(box,epoch,seq)
            );
            CREATE TABLE IF NOT EXISTS samples(
              box TEXT, epoch INTEGER, seq INTEGER, n INTEGER, elapsed_us INTEGER,
              cpu_us INTEGER, ram_mib_us INTEGER, PRIMARY KEY(box,epoch,seq,n)
            );
        """)
        self.key = None
        self.timer = None
        self.lock = threading.Lock()
        self.confirmed = False

    def _stop_once(self):
        # The callback must reference the exact fenced execution, never a reusable PID.
        with self.lock:
            if not self.confirmed:
                self.confirmed = self.stop() is True
            return self.confirmed

    def arm(self, box, boot, epoch, seq, issued_ns, cpu_baseline):
        # The caller must authenticate a grant bound to boot and a fresh challenge.
        now = self.clock()
        if self.key or not box or not boot or epoch < 1 or seq < 1 or cpu_baseline < 0:
            raise ValueError("invalid grant")
        if not 0 <= now - issued_ns < 5_000_000_000:
            raise ValueError("expired or future challenge")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute(
                "SELECT epoch,seq,state,boot FROM grants WHERE box=? ORDER BY epoch DESC,seq DESC LIMIT 1",
                (box,)).fetchone()
            if row and (row[2] != "stopped" or epoch <= row[0]):
                raise ValueError("stale or unfenced grant")
            if seq != 1:
                raise ValueError("renewal requires separate contiguous handoff")
            self.db.execute("INSERT INTO grants VALUES (?,?,?,?,?,'armed')",
                            (box, boot, epoch, seq, issued_ns))
        self.key = box, epoch, seq
        self.start = self.last = now
        self.base = self.cpu = cpu_baseline
        self.deadline = issued_ns + 5_000_000_000
        self.n = 0
        self.confirmed = False
        self.timer = threading.Timer(max(0, self.deadline-self.clock()) / 1e9, self._stop_once)
        self.timer.daemon = True
        try:
            self.timer.start()
        except Exception:
            self.timer = None
            self.fence()
            raise
        if self.clock() >= self.deadline:
            self.fence()
            raise ValueError("grant expired before admission")

    def fence(self):
        if self.key is None:
            return
        if not self._stop_once():
            raise RuntimeError("unconfirmed stop: quarantine")
        if self.timer:
            self.timer.cancel()
            self.timer.join()
            self.timer = None
        with self.db:
            self.db.execute("UPDATE grants SET state='stopped' WHERE box=? AND epoch=? AND seq=?", self.key)
        self.key = None

    def tick(self, counter):
        if self.key is None:
            raise ValueError("no active grant")
        try:
            now = self.clock()
            if now >= self.deadline or self.confirmed:
                self.fence()
                return None
            if now < self.last or now-self.last > 1_000_000_000:
                raise ValueError("clock or sampling gap")
            cpu = counter()
            if type(cpu) is not int or cpu < self.cpu:
                raise ValueError("counter regression")
            elapsed = (now-self.start)//1000
            event = (*self.key, self.n+1, elapsed, cpu-self.base, 4096*elapsed)
            with self.db:
                self.db.execute("INSERT INTO samples VALUES (?,?,?,?,?,?,?)", event)
            self.n += 1
            self.last, self.cpu = now, cpu
            if self.clock() >= self.deadline:
                self.fence()
            return event
        except Exception:
            self.fence()
            raise

    def close(self):
        try:
            self.fence()
        finally:
            self.db.close()
