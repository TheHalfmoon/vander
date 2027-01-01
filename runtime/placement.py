"""Transactional FIFO per tenant with persistent rotation across schedulers."""
import re
import time

from .adapter import Launch
from .coordinator import Coordinator
from .fleet import Cell, Pool


class Scheduler:
    def __init__(self, file, verify, clock=time.time_ns):
        self.inventory = Coordinator(file, verify, clock)
        self.db = self.inventory.db
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS pending(
                seq INTEGER PRIMARY KEY, id TEXT UNIQUE, tenant TEXT,
                image TEXT, epoch INTEGER, predecessor TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS turns(
                tenant TEXT PRIMARY KEY, served INTEGER);
            CREATE INDEX IF NOT EXISTS queue ON pending(tenant,seq);
        """)

    def register(self, name, report, profile, spare, observed_ns, proof):
        for field, minimum in (("available_cpus", 16), ("memory_mib", 120*1024)):
            if type(report.get(field)) is not int or report[field] < minimum:
                raise ValueError("invalid capacity")
        self.inventory.register(name, report, profile, spare, observed_ns, proof)

    def submit(self, identity, tenant, image, epoch=1):
        if (not all(type(x) is str and 0 < len(x) <= 128 for x in (identity, tenant))
                or not re.fullmatch("[a-f0-9]{64}", image)
                or type(epoch) is not int or epoch <= 0):
            raise ValueError("invalid reservation")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._enqueue(identity, tenant, image, epoch)

    def _enqueue(self, identity, tenant, image, epoch, predecessor=None):
        existing = self.db.execute("""
            SELECT tenant,image,epoch,retired FROM allocations WHERE id=?
            UNION ALL SELECT tenant,image,epoch,0 FROM pending WHERE id=?
            """, (identity, identity)).fetchone()
        if existing:
            if existing != (tenant, image, epoch, 0) or predecessor is not None:
                raise ValueError("conflicting or retired launch")
            return
        self.db.execute("""INSERT OR IGNORE INTO turns
                           SELECT ?,coalesce(max(served),0) FROM turns""", (tenant,))
        self.db.execute("""INSERT INTO pending(id,tenant,image,epoch,predecessor)
                           VALUES(?,?,?,?,?)""", (identity, tenant, image, epoch, predecessor))

    def _pool(self):
        now = self.inventory.clock()
        pool = Pool([Cell(name, cores, mib, image, spare, draining, 0 <= now-seen < 10**10)
                     for name, _, cores, mib, image, spare, draining, seen
                     in self.db.execute("SELECT * FROM workers")])
        for job, owner, image, worker in self.db.execute(
                "SELECT id,tenant,image,worker FROM allocations WHERE retired=0"):
            pool.history[job] = owner, image
            pool.leases[job] = worker
            pool.cells[worker].used += 1
        return pool

    def reserve(self):
        """Commit one eligible reservation. No dispatch or implicit expiry."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            pool = self._pool()
            heads = self.db.execute("""
                SELECT id,p.tenant,image,epoch FROM pending p LEFT JOIN turns USING(tenant)
                WHERE seq IN (SELECT min(seq) FROM pending GROUP BY tenant)
                ORDER BY coalesce(served,0), seq
            """)
            for job, tenant, image, epoch in heads:
                try:
                    name = pool.place(job, tenant, image, pool.revision)
                except RuntimeError:
                    continue  # quota, spare or profile unavailable
                boot, = self.db.execute("SELECT boot FROM workers WHERE name=?", (name,)).fetchone()
                self.db.execute("INSERT INTO allocations VALUES(?,?,?,?,?,?,0)",
                                (job, tenant, image, name, boot, epoch))
                self.db.execute("DELETE FROM pending WHERE id=?", (job,))
                self.db.execute("""INSERT OR REPLACE INTO turns
                                   SELECT ?,coalesce(max(served),0)+1 FROM turns""", (tenant,))
                return name, Launch(job, epoch, boot)
        return None

    def reconcile(self):
        """Identify unreachable or draining assignments. Never infer a stop."""
        with self.db:
            self.db.execute("BEGIN")
            pool = self._pool()
            return [(name, Launch(job, epoch, boot))
                    for name, job, epoch, boot in self.db.execute(
                        "SELECT worker,id,epoch,boot FROM allocations WHERE retired=0 ORDER BY id")
                    if pool.cells[name].draining or not pool.cells[name].healthy]

    def recover(self, name, key, replacement, evidence):
        """Retire only after verified fencing, then queue a fresh incarnation."""
        if type(replacement) is not str or not 0 < len(replacement) <= 128:
            raise ValueError("invalid replacement")
        binding = (name, key.identity, key.boot, key.epoch)
        if self.inventory.verify("fenced-and-empty", list(binding), evidence) is not True:
            raise PermissionError("independent stop evidence required")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("""UPDATE allocations SET retired=1
                WHERE worker=? AND id=? AND boot=? AND epoch=? AND retired=0
                RETURNING tenant,image""", binding).fetchone()
            if not row:
                raise KeyError(binding)
            self._enqueue(replacement, *row, key.epoch+1, key.identity)
