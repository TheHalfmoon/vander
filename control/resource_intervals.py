"""Per-epoch shadow meter, automatic witness replication, idempotent paired posting."""
from contextlib import closing, contextmanager, ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import threading
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .evidence import body
from .intervals import _authenticate, _integer, _public
from .store import DEFAULT, DEN, need, uid

EVENT = b"vander.scope.v1\0"
DEBIT = b"vander.shadow.post.v1\0"
LIMIT = 768
SECOND = 10**9


@contextmanager
def transaction(path):
    with closing(sqlite3.connect(path.absolute().as_uri()+"?mode=rw", uri=True,
                                 isolation_level=None, timeout=1)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=EXTRA")
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db


def provision(path):
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    with transaction(path) as db:
        db.execute("CREATE TABLE log(n INTEGER PRIMARY KEY, raw BLOB NOT NULL, sig BLOB NOT NULL)")
        db.execute("CREATE TABLE posted(id INTEGER PRIMARY KEY CHECK(id=1), raw BLOB, sig BLOB)")


def logical(paths):
    """Bounded logical bytes for an explicit operator-controlled inventory."""
    need(len(paths) <= 256, 409, "FILE_LIMIT")
    total = 0
    seen = set()
    for path in paths:
        try:
            s = path.lstat()
        except FileNotFoundError:
            continue
        key = s.st_dev, s.st_ino
        need(key not in seen and stat.S_ISREG(s.st_mode) and s.st_nlink == 1, 409, "FILE_TYPE")
        seen.add(key)
        total += s.st_size
    return total


def reading(scope, files, snapshots):
    from lab.smoke import clean
    reading = clean(scope)
    return dict(cpu_us=reading["cpu_stat"]["usage_usec"], ram=reading["memory_current_bytes"],
                stored=logical(files), retained=logical(snapshots), mono_ns=time.monotonic_ns())


def validate(point, prev):
    need(type(point) is dict and set(point) == {"cpu_us", "ram", "stored", "retained", "mono_ns"}
         and all(_integer(v) for v in point.values()) and point["ram"] <= 2**30
         and point["stored"] <= 2**40 and point["retained"] <= 300*2**20, 409, "SAMPLE")
    if prev:
        gap = point["mono_ns"] - prev["mono_ns"]
        need(0 < gap <= SECOND and prev["cpu_us"] <= point["cpu_us"], 409, "SAMPLE_GAP")


def history(db, binding, meter):
    prev = None
    tip = sha256(EVENT + meter + body(binding)).hexdigest()
    total = dict(cpu_us=0, ram_byte_ns=0, stored_byte_ns=0, snapshot_byte_ns=0, elapsed_ns=0)
    n, closed = 0, False
    for seq, raw, signature in db.execute("SELECT * FROM log ORDER BY n LIMIT ?", (LIMIT+1,)):
        need(not closed and n < LIMIT and seq == n+1, 409, "SEQUENCE")
        _authenticate(meter, signature, EVENT + raw)
        event = json.loads(raw)
        p, closed = event["point"], event["closed"]
        need(type(closed) is bool and raw == body(dict(n=seq, point=p, closed=closed, previous=tip)),
             409, "CHAIN")
        validate(p, prev)
        if prev:
            dt = p["mono_ns"] - prev["mono_ns"]
            total["elapsed_ns"] += dt
            total["cpu_us"] += p["cpu_us"] - prev["cpu_us"]
            for field, output in (("ram", "ram_byte_ns"), ("stored", "stored_byte_ns"),
                                  ("retained", "snapshot_byte_ns")):
                total[output] += prev[field]*dt
        need(total["elapsed_ns"] <= 60*SECOND and (not closed or prev is not None), 409, "WINDOW")
        tip = sha256(EVENT + raw + signature).hexdigest()
        prev, n = p, seq
    return n, tip, prev, closed, total


class Meter:
    """Private per-epoch files. Keep the witness and signing keys outside the worker."""
    def __init__(self, source, witness, binding, key):
        self.source, self.witness = Path(source), Path(witness)
        need(not self.source.samefile(self.witness), 409, "ONE_DOMAIN")
        self.key, self.public = key, _public(key)
        need(set(binding) == {"epoch", "boot", "box", "task", "grant_u"}
             and _integer(binding["grant_u"], 1, 10**9)
             and all(isinstance(v,str) and 0 < len(v) <= 256 for k,v in binding.items()
                     if k != "grant_u"), 409, "BINDING")
        self.binding = dict(binding)
        self.lock = threading.Lock()
        with transaction(self.source) as db:
            self.n, self.tip, self.last, self.closed, totals = history(db, self.binding, self.public)
            self.start = self.last["mono_ns"] - totals["elapsed_ns"] if self.n else None
        self.recover()

    def recover(self):
        """Replay at most one pending record. A missing prefix is never reconstructed."""
        with transaction(self.source) as src, transaction(self.witness) as dst:
            n, tip, _, _, _ = history(src, self.binding, self.public)
            count, anchor, _, _, _ = history(dst, self.binding, self.public)
            need(count in (n-1, n), 409, "ANCHOR_GAP")
            if count < n:
                row = src.execute("SELECT * FROM log WHERE n=?", (n,)).fetchone()
                need(json.loads(row[1])["previous"] == anchor, 409, "DIVERGENCE")
                dst.execute("INSERT INTO log VALUES(?,?,?)", row)
            else:
                need(tip == anchor, 409, "DIVERGENCE")
            return n, tip

    def append(self, point, *, closed=False):
        with self.lock:
            need(not self.closed and type(closed) is bool and self.n < LIMIT
                 and (not closed or self.n), 409, "CLOSED")
            validate(point, self.last)
            if self.n:
                need(point["mono_ns"] - self.start <= 60*SECOND, 409, "WINDOW")
            n = self.n + 1
            raw = body(dict(n=n, previous=self.tip, point=point, closed=closed))
            sig = self.key.sign(EVENT + raw)
            row = (n, raw, sig)
            with transaction(self.source) as db:
                self._extend(db, row)
            with transaction(self.witness) as db:
                self._extend(db, row)
            if not self.n:
                self.start = point["mono_ns"]
            self.n, self.last, self.closed = n, dict(point), closed
            self.tip = sha256(EVENT + raw + sig).hexdigest()

    def _extend(self, db, row):
        need(not db.execute("SELECT 1 FROM posted").fetchone(), 409, "POSTED")
        last = db.execute("SELECT * FROM log ORDER BY n DESC LIMIT 1").fetchone()
        need((not last and self.n == 0) or (last and last[0] == self.n
             and sha256(EVENT + last[1] + last[2]).hexdigest() == self.tip), 409, "STALE")
        db.execute("INSERT INTO log VALUES(?,?,?)", row)


def _price(left, right, binding):
    n, tip, _, closed, t = left
    need(left == right and closed, 409, "INCOMPLETE")
    # Keep all numerators exact until final truncation to micro-USD.
    scale = (2**20)*1000
    units = t["cpu_us"]*1024*DEFAULT["cpu_u_per_hour"]*scale
    units += t["ram_byte_ns"]*DEFAULT["ram_u_per_gib_hour"]
    units += (t["stored_byte_ns"]+t["snapshot_byte_ns"])*DEFAULT["stored_u_per_gib_hour"]
    amount = units // (DEN*scale)
    need(0 <= amount <= binding["grant_u"], 409, "GRANT_EXCEEDED")
    raw = body(dict(binding=binding, tip=tip, count=n, usage=t, shadow_u=amount,
                    tariff=DEFAULT["tariff"]))
    return raw


def verify(source, witness, binding, public, accounting_public, retained):
    """Independent replay against an externally retained, signed posting."""
    need(not source.samefile(witness) and accounting_public != public, 409, "ONE_DOMAIN")
    with transaction(source) as src, transaction(witness) as dst:
        raw = _price(history(src, binding, public), history(dst, binding, public), binding)
        row = dst.execute("SELECT raw,sig FROM posted WHERE id=1").fetchone()
        need(row and row[0] == raw, 409, "POST_CONFLICT")
        _authenticate(accounting_public, row[1], DEBIT + raw)
        expected = dict(data=json.loads(raw), signature=row[1].hex())
        need(body(expected) == body(retained), 409, "POST_ROLLBACK")
        return expected["data"]


def reconcile(service, version, statement_key, source, witness, binding, public, accounting_public, retained):
    """Read-only comparison with a single-epoch archived cell. Never issue a debit."""
    from .evidence import history as archived
    data = archived(service, binding["task"], version, statement_key)["data"]
    box = binding["box"]
    need(data["backend"] == "firecracker-dev" and not any(
         sample["box"] == box and sample["action"] == "restart" for sample in data["meter"]),
         409, "SINGLE_EPOCH")
    archived_bindings = data.get("vm_bindings")
    need(type(archived_bindings) is dict and archived_bindings.get(box) ==
         dict(epoch=binding["epoch"], boot=binding["boot"]), 409, "ARCHIVED_BINDING")
    entries = [e for e in data["entries"] if e["id"] == "vm/" + box and e["box"] == box]
    need(len(entries)==1 and entries[0]["reason"] == "firecracker-dev", 409, "NO_POST")
    with service.tx() as db:
        session = db.execute("SELECT epoch,boot FROM vm_sessions WHERE box=?", (box,)).fetchone()
        need(session and all(session[k] == binding[k] for k in ("epoch","boot"))
             and binding["grant_u"] == service.hold, 409, "BINDING")
    posting = verify(source, witness, binding, public, accounting_public, retained)
    entry = entries[0]
    need(0 <= entry["debit"] <= binding["grant_u"], 409, "GRANT_EXCEEDED")
    return dict(box=box, posted_u=entry["debit"], shadow_u=posting["shadow_u"],
                cpu_delta_us=posting["usage"]["cpu_us"]-entry["cpu"],
                difference_u=posting["shadow_u"]-entry["debit"])


def settle(source, witness, binding, public, accountant):
    """Post once in the witness DB. A retry returns the identical verified receipt."""
    need(not source.samefile(witness) and _public(accountant) != public, 409, "ONE_DOMAIN")
    with transaction(source) as src, transaction(witness) as dst:
        left = history(src, binding, public)
        right = history(dst, binding, public)
        raw = _price(left, right, binding)
        old = dst.execute("SELECT raw,sig FROM posted WHERE id=1").fetchone()
        if old:
            need(raw == old[0], 409, "POST_CONFLICT")
            _authenticate(_public(accountant), old[1], DEBIT + raw)
            sig = old[1]
        else:
            sig = accountant.sign(DEBIT + raw)
            dst.execute("INSERT INTO posted VALUES(1,?,?)", (raw, sig))
        return dict(data=json.loads(raw), signature=sig.hex())


@contextmanager
def capture(meter, scope, files, snapshots):
    need(len(set(files) | set(snapshots)) == len(files)+len(snapshots), 409, "OVERLAP")
    done, errors = threading.Event(), []
    def sample(closed=False):
        meter.append(reading(scope, files, snapshots), closed=closed)
    def watch():
        try:
            while not done.wait(.1):
                sample()
        except BaseException as exc:
            errors.append(exc)
            (scope.vmm / "cgroup.kill").write_text("1")
    sample()
    thread = threading.Thread(target=watch)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()
        need(not errors, 503, "MEASUREMENT_LOST")
    sample(True)


def drill(assets):
    """Execute the same bounded Cell and delegated cgroup used by firecracker-dev."""
    from lab import smoke
    from lab.cell import Cell, prepare
    from lab.scope import delegated
    smoke.bounded_unit()
    with delegated() as scope, tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        path = Path(tmp)
        root = path / "cell"
        root.mkdir(mode=0o700)
        prepare(assets, root)
        source, witness = path/"intervals", path/"audit"
        provision(source)
        provision(witness)
        key, accountant = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
        binding = dict(epoch=uid(), boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                       box=uid(), task="demo", grant_u=600)
        meter = Meter(source, witness, binding, key)
        data = root/"data.json"
        data.write_bytes(b"[3,7,11]")
        with smoke.sampling(scope, {}), ExitStack() as instances:
            cell = Cell(scope, root, instances)
            with capture(meter, scope, [data], cell.files):
                cell.command("boot", None)
                first = cell.command("run", json.loads(data.read_bytes()))
                need(first["result"]["sum"] == 21)
                cell.command("pause", None)
                time.sleep(.35)
                cell.command("resume", None)
                need(cell.command("run", None)["result"] == first["result"])
                stopped = cell.command("stop", None)
        receipt = settle(source, witness, binding, meter.public, accountant)
        need(receipt == settle(source, witness, binding, meter.public, accountant))
        usage = verify(source, witness, binding, meter.public, _public(accountant), receipt)["usage"]
        need(stopped["cpu_us"] > 0 and abs(usage["cpu_us"]-stopped["cpu_us"])*100 < stopped["cpu_us"],
             503, "CPU_DISAGREEMENT")
        need(usage["snapshot_byte_ns"] and usage["ram_byte_ns"]
             and usage["stored_byte_ns"] == usage["elapsed_ns"]*8)
        return dict(usage=usage, count=meter.n, reference_cpu_us=stopped["cpu_us"],
                    shadow_u=receipt["data"]["shadow_u"], replay=True)


def monitored(service, box, channel, path, key, drive):
    """Wrap one regular controller channel. Keep observations outside guest custody."""
    from lab.scope import Scope, CG
    from lab.guardian import _directory
    with service.tx() as db:
        session = db.execute("SELECT epoch, boot, scope FROM vm_sessions WHERE box=?", (box,)).fetchone()
        task = db.execute("SELECT task FROM boxes WHERE id=?", (box,)).fetchone()["task"]
    binding = dict(epoch=session["epoch"], boot=session["boot"], box=box, task=task, grant_u=service.hold)
    root = CG / session["scope"].lstrip("/")
    scope = Scope(root/"supervisor", root/"firecracker",
                  dict(requested=False, enabled=False, available={}))
    # The sidecar creates the cgroup before consuming its first boot command.
    until = time.monotonic()+5
    while True:
        try:
            scope.measure()
            break
        except (PermissionError,FileNotFoundError):
            need(time.monotonic()<until, 503, "SCOPE_NOT_READY")
            time.sleep(.01)
    pid = channel.process.cell_pid
    need((root/"supervisor"/"cgroup.procs").read_text().split() == [str(pid)], 503, "SCOPE_OWNER")
    args = Path(f"/proc/{pid}/cmdline").read_bytes().split(bytes(1))
    index = args.index(b"--guarded")
    cell = _directory(Path(os.fsdecode(args[index+1])))
    need(cell.parent == Path("/tmp") and cell.name.startswith("vander-cell-"), 503, "WORKSPACE")
    snapshots = [cell/"memory", cell/"state"]
    source, witness = path/"meter", path/"witness"
    provision(source)
    provision(witness)
    meter = Meter(source, witness, binding, key)
    def point():
        with service.tx() as db:
            size = db.execute("SELECT coalesce(sum(length(cast(content AS blob))),0) n "
                              "FROM files WHERE box=?", (box,)).fetchone()["n"]
        row = reading(scope, [], snapshots)
        row["stored"] = size
        meter.append(row)
    done, errors = threading.Event(), []
    def watch():
        try:
            while not done.wait(.1):
                point()
        except Exception as exc:
            errors.append(exc)
    class Channel:
        def call(self, action, data=None, timeout=15):
            need(not errors,503,"SAMPLER")
            if action != "stop":
                return channel.call(action,data,timeout)
            done.set()
            worker.join()
            need(not errors,503,"SAMPLER")
            point()
            result = channel.call("stop",data,timeout)
            need(result["pids"] == result["snapshot_bytes"] == 0,503,"STILL_ACTIVE")
            meter.append(dict(mono_ns=time.monotonic_ns(),cpu_us=result["cpu_us"],
                              retained=0,ram=0,stored=0),closed=True)
            return result
    point()
    worker = threading.Thread(target=watch)
    worker.start()
    try:
        drive(box,Channel())
    finally:
        done.set()
        worker.join()
    need(meter.closed,503,"UNCLOSED")
    return source, witness, binding, meter.public


def http_drill(assets):
    from .microvm import MicroVM
    from .__main__ import Server
    from .evidence import archive
    from clients.vander import Client

    meter = Ed25519PrivateKey.generate()
    account = Ed25519PrivateKey.generate()
    statement_key = os.urandom(32)
    class Observed(MicroVM):
        def drive(self, bid, channel):
            try:
                self.measured = monitored(self, bid, channel, path, meter, super().drive)
            except Exception as exc:
                self.failure = exc
                raise

    with tempfile.TemporaryDirectory(dir="/tmp") as tmp, ExitStack() as stack:
        path = Path(tmp)
        service = stack.enter_context(closing(Observed(path/"service",uid(),mode="firecracker-dev",assets=assets)))
        server = stack.enter_context(Server(service,0))
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        stack.callback(thread.join)
        stack.callback(server.shutdown)
        url = "http://127.0.0.1:"+str(server.server_port)
        c = Client(Client(service.owner,url).issue("demo","demo-task")["token"],url)
        try:
            with c.sandbox(task="demo-task",budget_u=2000,ttl_s=45,template="summary-v1") as box:
                c.write(box,"data.json","[3,7,11]")
                first=json.loads(list(c.run(box,["json-summary","data.json"]))[0]["data"])
                need(first["sum"]==21)
                c.pause(box)
                time.sleep(.35)
                c.resume(box)
                need(json.loads(list(c.run(box,["last-result"]))[0]["data"])==first)
            need(c.usage(box)["held_u"]==0)
        finally:
            if hasattr(service,"failure"):
                raise service.failure
        until = time.monotonic()+2
        while not hasattr(service,"measured"):
            if hasattr(service,"failure"):
                raise service.failure
            need(time.monotonic()<until,503,"MISSING_POST")
            time.sleep(.01)
        entry = archive(service,"demo-task",statement_key)
        args = service.measured
        receipt = settle(*args,account)
        need(receipt==settle(*args,account))
        result = reconcile(service,entry["version"],statement_key,*args,_public(account),receipt)
        usage = receipt["data"]["usage"]
        need(usage["ram_byte_ns"] and usage["stored_byte_ns"] and usage["snapshot_byte_ns"]
             and usage["cpu_us"] and result["cpu_delta_us"]==0,503,"COVERAGE")
        result.pop("box")
        return dict(result, usage=usage, count=receipt["data"]["count"], replay=True)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("--http", action="store_true")
    options = parser.parse_args()
    os.umask(0o077)
    assets = options.assets.resolve(strict=True)
    print(json.dumps(http_drill(assets) if options.http else drill(assets)))
