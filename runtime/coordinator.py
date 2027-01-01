"""Central host inventory. One local SQLite database, multiple controller workers."""
import sqlite3
import time

from .adapter import Launch
from .capabilities import DEFAULT, admit, capacity_ok, check_host
from .fleet import Cell, Pool
from .qualification import blockers


class Coordinator:
    def __init__(self, file, verifier, clock=time.time_ns):
        self.verify, self.clock = verifier, clock
        self.db = sqlite3.connect(file, timeout=5)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS workers(
          name TEXT PRIMARY KEY, boot TEXT UNIQUE, cores INTEGER, mib INTEGER,
          image TEXT, spare INTEGER, draining INTEGER DEFAULT 0, seen INTEGER);
        CREATE TABLE IF NOT EXISTS allocations(
          id TEXT PRIMARY KEY, tenant TEXT, image TEXT, worker TEXT, boot TEXT,
          epoch INTEGER, retired INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS active ON allocations(retired,worker);
        """)

    def register(self, name, report, profile, spare, observed_ns, proof):
        check_host(report)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            now = self.clock()
            if (not name or type(spare) is not bool or type(observed_ns) is not int
                    or not 0 <= now - observed_ns < 10**10
                    or blockers(report, profile, lambda p: self.verify(
                        "register", [name, report, p, spare, observed_ns], proof))):
                raise PermissionError("unqualified or stale worker")
            old = self.db.execute("SELECT boot,seen FROM workers WHERE name=?", (name,)).fetchone()
            if old and (observed_ns <= old[1] or old[0] != profile.boot):
                raise PermissionError("stale heartbeat or changed boot, re-enroll with new name")
            values = (name, profile.boot, report["available_cpus"], report["memory_mib"],
                      profile.image_sha256, spare, observed_ns)
            if old:
                if not self.db.execute("""UPDATE workers SET seen=? WHERE name=? AND boot=?
                       AND cores=? AND mib=? AND image=? AND spare=?""",
                       (observed_ns, *values[:-1])).rowcount:
                    raise PermissionError("profile changed")
            else:
                self.db.execute("INSERT INTO workers VALUES(?,?,?,?,?,?,0,?)", values)

    def drain(self, name):
        with self.db:
            if not self.db.execute("UPDATE workers SET draining=1 WHERE name=?", (name,)).rowcount:
                raise KeyError(name)
            return self.db.execute("SELECT id FROM allocations WHERE worker=? AND retired=0",
                                   (name,)).fetchall()

    def place(self, identity, tenant, image, epoch, *, requirements=DEFAULT):
        admit(image, requirements)
        if not identity or not tenant or type(epoch) is not int or epoch <= 0:
            raise ValueError("invalid allocation")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            now = self.clock()
            old = self.db.execute("SELECT * FROM allocations WHERE id=?", (identity,)).fetchone()
            if old:
                if (old[1], old[2], old[5], old[6]) != (tenant, image, epoch, 0):
                    raise ValueError("conflicting allocation")
                return old[3], Launch(identity, epoch, old[4])
            rows = self.db.execute("SELECT * FROM workers").fetchall()
            pool = Pool([Cell(name, cores, mib, img, spare, draining,
                              capacity_ok(cores, mib) and 0 <= now-seen < 10**10)
                         for name, _, cores, mib, img, spare, draining, seen in rows])
            for job, owner, img, worker in self.db.execute(
                    "SELECT id,tenant,image,worker FROM allocations WHERE retired=0"):
                pool.history[job] = owner, img
                pool.leases[job] = worker
                pool.cells[worker].used += 1
            name = pool.place(identity, tenant, image, 0)
            boot = next(row[1] for row in rows if row[0] == name)
            self.db.execute("INSERT INTO allocations VALUES(?,?,?,?,?,?,0)",
                            (identity, tenant, image, name, boot, epoch))
            return name, Launch(identity, epoch, boot)

    def retire(self, name, key, evidence):
        binding = (name, key.identity, key.boot, key.epoch)
        if self.verify("fenced-and-empty", list(binding), evidence) is not True:
            raise PermissionError("independent stop evidence required")
        with self.db:
            if not self.db.execute("""UPDATE allocations SET retired=1
                 WHERE worker=? AND id=? AND boot=? AND epoch=?""", binding).rowcount:
                raise KeyError(binding)
