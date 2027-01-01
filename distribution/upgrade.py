"""Trusted offline SQLite transitions. Run under the cell lock, once per process."""
from contextlib import closing
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import time
import zipfile

if __package__:
    from . import manage
else:
    import manage

check = manage.check
# Exact deterministic manage.bundle output at 3e515666f63af4190d6528424002cdfa91fa6da2.
V6 = "aac36bf1862693aa3fe42c480953187abd3d852f914f43b4787a4f40f1368537"
REPORT = "migration.json"


def database_name(name):
    return name in ("data.db", "data-v3.db") or bool(re.fullmatch(r"generation-[0-9a-f]{32}\.db", name))


def managed(name):
    return database_name(name) or name in (REPORT, REPORT + ".next")


def install(home, release, root, *, historical):
    """Caller verifies the signature first. Never allow V6 as an incoming release."""
    digest = release["sha"]
    archive = home / (digest + ".zip")
    check(archive.is_file() and not archive.is_symlink(), "Missing release")
    if not historical or digest != V6:
        return manage.install(archive, root, digest)
    with archive.open("rb") as stream:
        data = stream.read(20 << 20)
    check(len(data) < 20 << 20 and hashlib.sha256(data).hexdigest() == V6, "Historical pin mismatch")
    # Every name, path, mode and byte belongs to the reviewed ZIP above.
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        package.extractall(root)


def _write(home, record):
    path = home / (REPORT + ".next")
    stream = path.open("x", encoding="ascii")
    try:
        with stream as out:
            json.dump(record, out, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        path.replace(home / REPORT)
    except Exception:
        path.unlink(missing_ok=True)
        raise


def recover(home, cfg):
    """The atomically selected generation alone decides which side committed."""
    try:
        _recover(home, cfg)
    except Exception:
        raise ValueError("Migration recovery unavailable. Check storage and retry") from None


def _recover(home, cfg):
    (home / (REPORT + ".next")).unlink(missing_ok=True)
    path = home / REPORT
    if not path.exists():
        return
    record = json.loads(path.read_bytes())
    if record["result"] == "running":
        committed = record["generation"] == cfg.get("database", "data.db")
        record["result"] = "recovered-committed" if committed else "recovered-aborted"
        _write(home, record)
        print(record["result"], file=sys.stderr)


def _verify_copy(db, mode):
    manage.validate_db(db)
    check(db.execute("SELECT backend FROM profile").fetchall() == [(mode,)], "Backend mismatch")
    check(not db.execute("""SELECT 1 FROM credentials WHERE revoked!=1
                          UNION ALL SELECT 1 FROM jobs WHERE state NOT IN ('succeeded','failed')
                          OR payload IS NOT NULL""").fetchone(), "Drain first")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    check(version in (0, 7), "Unknown database version")
    return version


def transition(home, cfg, args, tmp, db, stage, verify, preflight, publish):
    """Only local compatible readers. No rewind of balances, identities or audit rows."""
    started = time.monotonic()
    generation = "generation-" + secrets.token_hex(16) + ".db"
    record = dict(action=args.action, result="running", generation=generation, destination="local-file")

    def progress(phase, **fields):
        record.update(phase=phase, elapsed_ms=int(1000 * (time.monotonic() - started)), **fields)
        _write(home, record)

    try:
        progress("source")
        mode = cfg["mode"]
        check(mode in ("simulation", "linux-dev"), "Unsupported backend")
        source = cfg["active"]
        verify(cfg["key"], source)
        previous_root = tmp / "previous"
        install(home, source, previous_root, historical=True)
        progress("target", source_sequence=source["sequence"])
        if args.action == "upgrade":
            highest = cfg["highest"]
            stage(home, cfg, args)
            check(cfg["highest"] == highest + 1, "Expected next signed sequence")
        else:
            check(args.action == "rollback" and cfg["previous"] and "prior_version" in cfg,
                  "No compatible rollback")
            cfg.update(active=cfg["previous"], previous=None)
        release = cfg["active"]
        verify(cfg["key"], release)
        root = tmp / "release"
        install(home, release, root, historical=args.action == "rollback")
        manage.ROOT = root
        sys.path.insert(0, str(root))
        progress("preflight", target_sequence=release["sequence"])
        from control.policy import Limits
        limits = Limits(**cfg["limits"])
        Service, _ = preflight(mode, tmp, limits)
        progress("snapshot")
        candidate = tmp / "migration.db"
        manage.snapshot(db, candidate)
        with closing(sqlite3.connect(candidate)) as conn:
            before = _verify_copy(conn, mode)
            if args.action == "upgrade":
                cfg["prior_version"] = before
                after = 7
            else:
                after = cfg.pop("prior_version")
            check(type(after) is int and after in (0, 7), "Unsupported rollback")
            progress("migrate", source_version=before, target_version=after,
                     journal_rows=conn.execute("SELECT count(*) FROM journal").fetchone()[0])
            conn.execute(f"PRAGMA user_version={after}")
        Service(candidate, secrets.token_hex(32), mode=mode, bootstrap=False, limits=limits).sweep()
        with closing(sqlite3.connect(candidate)) as conn:
            check(_verify_copy(conn, mode) == after, "Unexpected database version")
        progress("reader")
        # Fresh interpreter isolates the prior package's imports and schema from the target.
        subprocess.run([sys.executable, "-I", "-B", "-c",
                        "import sys, sqlite3; sys.path.insert(0,sys.argv[1]); "
                        "from distribution import manage; "
                        "manage.validate_db(sqlite3.connect(sys.argv[2],uri=True))",
                        str(previous_root), candidate.as_uri() + "?mode=ro"],
                       timeout=30, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        progress("prepare")
        manage.snapshot(candidate, home / generation)
        cfg.update(database=generation)
        progress("publish")
        publish(home, cfg)
        progress("complete", result="committed")
    except Exception as error:
        # Neither exception text nor CLI inputs belong in local migration telemetry.
        try:
            committed = json.loads((home / "cell.json").read_bytes()).get("database") == generation
        except Exception:
            raise ValueError("Migration outcome unknown. Inspect selected generation before retry") from None
        result = "committed" if committed else "failed"
        message = "Migration " + result + " during " + record["phase"]
        try:
            progress(record["phase"], result=result,
                     failure="io" if isinstance(error, OSError) else "validation")
        except Exception:
            raise ValueError(message + ". Report unavailable") from None
        raise ValueError(message + ". Check migration.json") from None
    print("Activated", release["sequence"])
