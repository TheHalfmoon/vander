"""Trusted Linux processes sharing one private SQLite queue and host kernel.

One local guest per non-spare process. No production profile or remote authority.
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import secrets
import time

from control.microvm import BOOT, Channel, gone
from lab import guardian
from lab.cell import Template
from .capabilities import DEFAULT
from .fleet import Cell, Pool
from .placement import Scheduler
from .upstream_memory import can_place


def _require(condition):
    if not condition:
        raise PermissionError("missing or stale development binding")


def _process(pid):
    try:
        stat = Path("/proc", str(pid), "stat").read_text().rsplit(")", 1)[1].split()
        return None if stat[0] in ("Z", "X") else int(stat[19])
    except (OSError, ValueError, IndexError):
        return None


class _Slot(Cell):
    @property
    def capacity(self):
        return 1


class _LocalPool(Pool):
    def place(self, launch_id, tenant, profile, revision):
        if len(self.leases) >= 2 or not can_place((1+len(self.leases))*1024):
            raise RuntimeError("local guest ceiling")
        return super().place(launch_id, tenant, profile, revision)


class LocalScheduler(Scheduler):
    """A dedicated development database. Use submit/reserve, never direct place."""
    def __init__(self, directory, clock=time.monotonic_ns):
        self.root = guardian._directory(directory)
        self.boot = BOOT.read_text().strip()
        super().__init__(self.root/"local-dispatch.sqlite", self._verify, clock)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS development_workers(
                name TEXT PRIMARY KEY, pid INTEGER, start INTEGER, kernel_boot TEXT,
                kvm_api INTEGER, incarnation TEXT UNIQUE);
            CREATE UNIQUE INDEX IF NOT EXISTS distinct_development_process
              ON development_workers(kernel_boot,pid,start);
            CREATE TABLE IF NOT EXISTS dispatches(
                id TEXT PRIMARY KEY, nonce TEXT UNIQUE, secret BLOB, scope TEXT,
                kernel_boot TEXT, phase TEXT);
        """)

    def close(self):
        self.db.close()

    def register(self, *args, **kwargs):
        raise PermissionError("use an in-process development heartbeat")

    def submit(self, identity, tenant, image, epoch=1, *, requirements=DEFAULT):
        if requirements is not DEFAULT:
            raise ValueError("fixed development guest only")
        super().submit(identity, tenant, image, epoch)

    def _pool(self):
        now = self.inventory.clock()
        cells = []
        for name, cores, mib, image, spare, draining, seen, pid, start, boot in self.db.execute("""
            SELECT w.name,w.cores,w.mib,w.image,w.spare,w.draining,w.seen,d.pid,d.start,d.kernel_boot
            FROM workers w JOIN development_workers d ON d.name=w.name AND d.incarnation=w.boot
            WHERE d.kvm_api=12"""):
            live = (boot == self.boot and 0 <= now-seen < 10**10 and _process(pid) == start
                    and start is not None)
            cells.append(_Slot(name,cores,mib,image,spare,draining,live))
        pool = _LocalPool(cells)
        for job, owner, image, worker in self.db.execute(
                "SELECT id,tenant,image,worker FROM allocations WHERE retired=0"):
            pool.history[job] = owner, image
            pool.leases[job] = worker
            pool.cells[worker].used += 1
        return pool

    def _verify(self, operation, binding, evidence):
        if operation != "fenced-and-empty" or evidence != "local-guardian":
            return False
        row = self.db.execute("""SELECT d.nonce,d.secret,d.scope,d.kernel_boot,d.phase
            FROM allocations a JOIN dispatches d USING(id)
            WHERE a.worker=? AND a.id=? AND a.boot=? AND a.epoch=? AND a.retired=0""",
            binding).fetchone()
        if not row:
            return False
        nonce, secret, scope, boot, phase = row
        return phase == "never-started" or (
            guardian.verify(self.root, secret, nonce, boot, scope) and gone(boot,scope))

    def release(self, name, key, replacement=None):
        """Refuse live claims. Seal never-dispatched stale assignments under the writer lock."""
        _require(type(key.epoch) is int)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            _require(self.db.execute("""SELECT 1 FROM allocations WHERE worker=? AND id=?
                     AND boot=? AND epoch=? AND retired=0""",
                     (name,key.identity,key.boot,key.epoch)).fetchone())
            if not self.db.execute("SELECT 1 FROM dispatches WHERE id=?", (key.identity,)).fetchone():
                cell = self._pool().cells[name]
                _require(cell.draining or not cell.healthy)
                self.db.execute("INSERT INTO dispatches(id,phase) VALUES(?,'never-started')",
                                (key.identity,))
        if replacement is None:
            self.inventory.retire(name,key,"local-guardian")
        else:
            self.recover(name,key,replacement,"local-guardian")


class Worker:
    """One enrolled worker process with a sealed, fixed guest image."""
    def __init__(self, scheduler, name, assets, *, spare=False):
        _require(os.getuid() == os.geteuid() != 0 and type(name) is str and 0 < len(name) <= 128
                 and type(spare) is bool and os.uname().machine == "x86_64")
        self.scheduler, self.name, self.spare = scheduler, name, spare
        self.pid, self.incarnation = os.getpid(), secrets.token_hex(16)
        self.template = Template(assets)
        self.image = self.template.initrd_sha256
        try:
            self.heartbeat()
        except BaseException:
            self.template.close()
            raise

    def close(self):
        self.template.close()

    def heartbeat(self):
        _require(self.pid == os.getpid())
        with open("/dev/kvm","rb+") as device:
            api = fcntl.ioctl(device.fileno(),0xae00)
        cores = len(os.sched_getaffinity(0))
        mib = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // (1 << 20)
        start = _process(self.pid)
        _require(api == 12 and cores and start is not None and can_place(1024))
        db = self.scheduler.db
        with db:
            db.execute("BEGIN IMMEDIATE")
            now = self.scheduler.inventory.clock()
            old = db.execute("SELECT boot,seen FROM workers WHERE name=?", (self.name,)).fetchone()
            if old:
                _require(old[0] == self.incarnation and old[1] < now)
                db.execute("UPDATE workers SET seen=?,cores=?,mib=? WHERE name=?",
                           (now,cores,mib,self.name))
            else:
                _require(not db.execute("""SELECT 1 FROM development_workers
                    WHERE kernel_boot=? AND pid=? AND start=?""",(self.scheduler.boot,self.pid,start)).fetchone())
                db.execute("INSERT INTO workers VALUES(?,?,?,?,?,?,0,?)",
                           (self.name,self.incarnation,cores,mib,self.image,self.spare,now))
                db.execute("INSERT INTO development_workers VALUES(?,?,?,?,?,?)",
                           (self.name,self.pid,start,self.scheduler.boot,api,self.incarnation))

    def _check(self, key):
        scheduler = self.scheduler
        _require(type(key.epoch) is int and self.pid == os.getpid() and key.boot == self.incarnation)
        pool = scheduler._pool()
        cell = pool.cells[self.name]
        _require(cell.healthy and not cell.draining and not cell.spare and cell.used == 1
                 and len(pool.leases) <= 2 and can_place(1024)
                 and any(c.healthy and c.spare and not c.draining and c.profile == self.image
                         and not c.used for c in pool.cells.values()))
        _require(scheduler.db.execute("""SELECT 1 FROM allocations WHERE id=? AND worker=?
                 AND boot=? AND epoch=? AND image=? AND retired=0""",
                 (key.identity,self.name,key.boot,key.epoch,self.image)).fetchone())
        _require(not scheduler.db.execute("SELECT 1 FROM dispatches WHERE id=?", (key.identity,)).fetchone())

    @contextmanager
    def run(self, key):
        """Only the fixed guest calculator. A lost reply cannot authorize another boot."""
        scheduler = self.scheduler
        db = scheduler.db
        with db:
            db.execute("BEGIN IMMEDIATE")
            self._check(key)
        channel = Channel(self.template)
        try:
            nonce, secret = secrets.token_hex(16), os.urandom(32)
            group = channel.bind()
            channel.claim(scheduler.root,secret,nonce,scheduler.boot,group)
            with db:
                db.execute("BEGIN IMMEDIATE")
                self._check(key)
                db.execute("INSERT INTO dispatches VALUES(?,?,?,?,?,'claimed')",
                           (key.identity,nonce,secret,group,scheduler.boot))
            boot = channel.call("boot")
            _require(boot["pids"] > 0)
            result = channel.call("run",[2,3])["result"]
            _require(result == dict(sum=5,count=2,min=2,max=3,sequence=1))
            with db:
                db.execute("UPDATE dispatches SET phase='observed' WHERE id=?", (key.identity,))
            yield result
            channel.call("stop")
        finally:
            channel.close()
