"""Offline shadow ledger for one 256 MiB fixture per run. No collection.

The simulator prices observed cgroup CPU and reserved VM RAM, including boot.
Duration uses a single monotonic clock across both processes. RAM is assigned
to intervals starting with a live process. Memory counters are diagnostics.
Snapshot creation latency is not storage dwell. Only an explicit retention
interval with allocated bytes contributes storage. Uncertain trials are waived
in full immediately after fencing, without pretending this enforces a live grant.
"""
from contextlib import closing, contextmanager
import hashlib
import json
import re
import sqlite3

from control.store import DEFAULT, DEN

HOLD = 140
RAM_MIB = 256
MAX_GAP_NS = 1_000_000_000
MIB = 1 << 20


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _run(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("invalid run ID")
    return value


def _uint(value):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError("invalid unsigned counter")
    return value


@contextmanager
def _transaction(path):
    if str(path) in ("", ":memory:"):
        raise ValueError("persistent path required")
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS shadow_runs(
            run_id TEXT PRIMARY KEY, tariff TEXT NOT NULL,
            held INTEGER NOT NULL, spent INTEGER NOT NULL DEFAULT 0,
            digest TEXT, invoice TEXT,
            CHECK ((invoice IS NULL AND digest IS NULL AND held=140 AND spent=0)
                OR (invoice IS NOT NULL AND digest IS NOT NULL AND held=0
                    AND spent BETWEEN 0 AND 140)))""")
        yield db


def reserve(path, run_id):
    """Commit before launch. A reused ID never authorizes another launch."""
    _run(run_id)
    with _transaction(path) as db:
        if db.execute("SELECT 1 FROM shadow_runs WHERE run_id=?", (run_id,)).fetchone():
            raise ValueError("run already reserved")
        db.execute("INSERT INTO shadow_runs(run_id,tariff,held) VALUES(?,?,?)",
                   (run_id, _json(DEFAULT), HOLD))
    return dict(run_id=run_id, held_u=HOLD, tariff=DEFAULT["tariff"], shadow=True)


def _check_events(item):
    if not isinstance(item, dict):
        raise ValueError("invalid limits record")
    events = item.get("memory_events", {})
    if not isinstance(events, dict) or any(
            _uint(events.get(k, 0)) for k in ("max", "oom", "oom_kill", "oom_group_kill")):
        raise ValueError("memory limit event")


def _measure(report, prices):
    if _uint(report.get("guest_mib", RAM_MIB)) != RAM_MIB:
        raise ValueError("unexpected allocation")
    rows = report.get("samples")
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError("missing samples")
    for key in ("cold", "restored", "before_stop", "final"):
        _check_events(report.get(key, {}))
    cold_end = None
    phase = "cold"
    live = set()
    reaped = set()
    active_ns = previous = cpu = peak = pids = 0
    for i, row in enumerate(rows):
        _check_events(row)
        at, current, memory, high, count = (
            _uint(row.get(k)) for k in ("at_ns","cpu_us","memory_bytes","peak_bytes","pids"))
        if (i and at <= previous) or current < cpu or high < peak or memory > high:
            raise ValueError("counter regression")
        if at - previous > MAX_GAP_NS:
            raise ValueError("sampling gap")
        if i == 0 and row.get("phase") != "cold":
            raise ValueError("missing cold phase")
        if row.get("phase") not in (phase, "restored"):
            raise ValueError("invalid phase order")
        if row["phase"] != phase and phase not in reaped:
            raise ValueError("cold terminal sample missing")
        if not i and (current or count):
            raise ValueError("nonzero initial scope")
        if phase != row["phase"]:
            cold_end = cpu
        phase = row["phase"]
        if count:
            if phase in reaped:
                raise ValueError("phase restarted after terminal sample")
            live.add(phase)
        elif phase in live:
            reaped.add(phase)
        if pids:
            active_ns += at - previous
        previous, cpu, peak, pids = at, current, high, count
    if live != {"cold","restored"}:
        raise ValueError("missing active phase")
    if pids or reaped != live:
        raise ValueError("restored terminal sample missing")
    counter = report["final"].get("cpu_stat")
    if (not isinstance(counter,dict) or _uint(counter.get("usage_usec"))!=cpu
            or _uint(report["cold"].get("cpu_us"))!=cold_end
            or _uint(report["restored"].get("cpu_us"))!=cpu-cold_end):
        raise ValueError("phase CPU mismatch")
    ram = RAM_MIB * (active_ns // 1000)
    size = _uint(report.get("snapshot_bytes"))
    latency = _uint(report.get("snapshot_us"))
    stored = _uint(report.get("snapshot_retained_us", 0))
    if stored:
        stored *= (_uint(report.get("allocated_bytes")) + MIB - 1) // MIB
    units = (cpu * 1024 * prices["cpu_u_per_hour"] +
             ram * prices["ram_u_per_gib_hour"] +
             stored * prices["stored_u_per_gib_hour"])
    spent, residual = divmod(units, DEN)
    return dict(cpu_us=cpu, ram_mib_us=ram, stored_mib_us=stored,
                snapshot_bytes=size, snapshot_us=latency, peak_bytes=peak,
                measured_u=spent, residual=residual)


def settle(path, report):
    """Atomic once-only settlement. Retry an unconfirmed stop after fencing."""
    if not isinstance(report, dict):
        raise ValueError("expected report")
    encoded = _json(report)
    report = json.loads(encoded)
    run = _run(report.get("run_id"))
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    with _transaction(path) as db:
        row = db.execute("SELECT tariff,held,digest,invoice FROM shadow_runs WHERE run_id=?",
                         (run,)).fetchone()
        if not row:
            raise ValueError("unreserved run")
        tariff, hold, prior, invoice = row
        if prior:
            if prior != digest:
                raise ValueError("conflicting replay")
            return json.loads(invoice)
        final = report.get("final")
        if (not isinstance(final, dict) or _uint(final.get("pids_current")) != 0
                or report.get("files_removed") is not True
                or any(not isinstance(report.get(k), dict) or report[k].get("reaped") is not True
                       for k in ("cold", "restored"))):
            raise ValueError("unconfirmed stop or cleanup")
        prices = json.loads(tariff)
        result = dict(run_id=run, shadow=True, tariff=prices["tariff"], report_sha256=digest,
                      reserved_u=hold, held_u=0, status="waived", spent_u=0)
        try:
            result.update(_measure(report, prices))
            if result["measured_u"] > hold:
                raise ValueError("exceeds reservation")
        except ValueError as exc:
            result["reason"] = str(exc)
        else:
            result.update(status="settled", spent_u=result["measured_u"])
        result["released_u"] = hold - result["spent_u"]
        db.execute("UPDATE shadow_runs SET held=0,spent=?,digest=?,invoice=? WHERE run_id=?",
                   (result["spent_u"], digest, _json(result), run))
        return result
