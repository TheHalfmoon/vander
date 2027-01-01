"""Single-user offline installer. Run from a separately trusted bootstrap directory."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import sys
import tempfile
import time
from contextlib import closing, contextmanager

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manage
import upgrade
from manage import check

VM = "firecracker-dev"
MODES = ("simulation", "linux-dev", VM)


def message(sequence, issued, sha):
    check(type(sequence) is int and sequence > 0 and type(issued) is int, "Invalid sequence or date")
    check(re.fullmatch("[a-f0-9]{64}", sha), "Invalid digest")
    return f"vander-cell-v1\n{sequence}\n{issued}\n{sha}\n".encode()


def sign(args):
    key = Ed25519PrivateKey.from_private_bytes(args.private.read_bytes())
    issued = int(time.time())
    sha = manage.checksum(args.package)
    signature = key.sign(message(args.sequence, issued, sha))
    with args.manifest.open("x") as out:
        json.dump(dict(sequence=args.sequence, issued=issued, sha=sha, signature=signature.hex()), out)


def verify(key, release, fresh=False):
    check(set(release) == {"sequence", "issued", "sha", "signature"}, "Invalid manifest")
    data = message(release["sequence"], release["issued"], release["sha"])
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(bytes.fromhex(release["signature"]), data)
    if fresh:
        check(0 <= time.time() - release["issued"] < 86400, "Check clock or refresh signed release")


def stage(home, cfg, args):
    release = json.loads(args.manifest.read_bytes())
    verify(cfg["key"], release, fresh=True)
    check(release["sequence"] > cfg["highest"], "Release replay")
    dest = home / (release["sha"] + ".zip")
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            candidate = Path(tmp) / "package"
            with args.package.open("rb") as src:
                data = src.read(20 << 20)
            check(len(data) < 20 << 20, "Oversized package")
            candidate.write_bytes(data)
            check(manage.checksum(candidate) == release["sha"], "Digest mismatch")
            os.link(candidate, dest)
    cfg.update(active=release, previous=cfg.get("active"), highest=release["sequence"])


@contextmanager
def exclusive(home):
    with (home / "lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def publish(home, cfg):
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        candidate = Path(tmp) / "config"
        candidate.write_text(json.dumps(cfg, indent=2))
        candidate.replace(home / "cell.json")


def preflight(mode, tmp, limits):
    check(sys.version_info >= (3, 11) and sqlite3.sqlite_version_info >= (3, 24), "Python/SQLite too old")
    check(shutil.disk_usage(tmp).free >= 64 << 20, "Need 64 MiB free")
    check(mode in MODES, "Unsupported backend")
    if mode == "linux-dev":
        check(sys.platform == "linux", "Linux required")
        from runner.worker import run
        check(run(["pwd"], {}, 2, lambda *_: None)["exit_code"] == 0, "Linux probe failed")
    from control.service import Service
    from control.__main__ import Server
    owner = secrets.token_hex(32)
    probe = Service(tmp / "probe.db", owner, mode=mode, limits=limits)
    token = probe.request("POST", "/v1/keys", owner, dict(
        project="demo", task="demo-task", scopes=["run", "stop"], ttl_s=600), "probe")[1]["token"]
    box = probe.request("POST", "/v1/sandboxes", token, dict(
        task="demo-task", template="python-v1", ttl_s=600, budget_u=500), "create")[1]["resource"]
    probe.request("DELETE", "/v1/sandboxes/" + box, token, key="stop")
    return Service, Server


def database(home, cfg):
    name = cfg.get("database", "data.db")
    check(upgrade.database_name(name), "Invalid database generation")
    return home / name


def diagnostics(home, cfg, live):
    with closing(sqlite3.connect(database(home, cfg).as_uri() + "?mode=ro", uri=True)) as db:
        check(db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "Database damaged")
        check(db.execute("SELECT backend FROM profile").fetchall() == [(cfg["mode"],)], "Backend mismatch")
        check(cfg["mode"] in MODES, "Unknown mode")
        report = dict(mode=cfg["mode"], sequence=cfg["active"]["sequence"],
                      free_bytes=shutil.disk_usage(home).free,
                      sandboxes=dict(db.execute("""SELECT CASE WHEN state IN ('STARTING','READY','PAUSED',
                          'TERMINATED','QUARANTINE','STOPPING') THEN state ELSE 'OTHER' END,count(*)
                          FROM boxes GROUP BY 1""")),
                      pending_events=db.execute("SELECT count(*) FROM outbox WHERE delivered=0").fetchone()[0],
                      net_u=db.execute("SELECT coalesce(sum(debit),0) FROM journal").fetchone()[0])
        if cfg["mode"] == VM:
            report.update(vm_samples=db.execute("SELECT count(*) FROM vm_samples").fetchone()[0],
                          peak_bytes=db.execute("SELECT coalesce(max(peak),0) FROM vm_samples").fetchone()[0],
                          kvm_access=os.access("/dev/kvm", os.R_OK | os.W_OK), production=False)
    if live:
        for path, expected in (("/", 200), ("/v1/system", 401)):
            with closing(http.client.HTTPConnection("127.0.0.1", cfg["port"], timeout=3)) as client:
                client.request("GET", path)
                response = client.getresponse()
                check(response.status == expected, "Unexpected HTTP response")
                if expected == 401:
                    check(json.loads(response.read())["code"] == "AUTH", "Auth probe failed")
        report["http"] = "ok"
    print(json.dumps(report))


def export(service, dest):
    with service.tx() as db, dest.open("x", encoding="utf8") as out:
        tables = ("tasks", "members", "budgets", "journal", "audit", "samples", "settings", "boxes",
                  "credits", "movements", "postings", "statements")
        if service.mode == VM:
            tables += ("vm_samples",)
        for table in tables:
            for row in db.execute(f"SELECT * FROM {table}"):
                print(json.dumps(dict(table=table, row=dict(row))), file=out)


def vm_action(home, cfg, args, tmp, db, limits):
    """Separate lifecycle. No migration, backend substitution or database rewind."""
    check(sys.platform == "linux" and os.geteuid() != 0 and os.uname().machine == "x86_64",
          "Firecracker development requires an unprivileged x86-64 Linux host")
    check(not getattr(args, "from_v2", False), "Incompatible VM migration")
    from control.microvm import MicroVM
    from control.__main__ import Server
    assets = Path(cfg["assets"])
    action = args.action
    check(assets.is_absolute() and assets.is_dir() and not assets.resolve().is_relative_to(home.resolve()),
          "External VM assets required")
    if action in ("setup", "upgrade", "serve"):
        check(os.access("/dev/kvm", os.R_OK | os.W_OK) and Path("/usr/bin/systemd-run").is_file(),
              "KVM access and systemd-run required")
        check(shutil.disk_usage("/tmp").free > 768 << 20, "Insufficient guest staging space")
        from supply.provenance import verify_assets
        verify_assets(assets)
        # MicroVM constructs and verifies its sealed template before publication.
    if action == "setup":
        check(args.cap >= 600, "Minimum VM budget is 600")
        (home / "owner").write_text(secrets.token_urlsafe(48))
        if args.restore:
            source, sha = args.restore
            manage.snapshot(Path(source), db, sha, vm=True, ledger=args.ledger, head=args.head)
    elif action == "erase-credential":
        from distribution.deletion import erase
        print(erase(db, args.ledger, args.head, args.credential))
        return
    elif action == "backup":
        manage.snapshot(db, args.destination, vm=True)
        print(manage.checksum(args.destination))
        return
    elif action == "upgrade":
        candidate = tmp / "candidate.db"
        manage.snapshot(db, candidate, vm=True)
        db = candidate
    elif action == "uninstall":
        manage.snapshot(db, tmp / "check.db", vm=True)
        return remove_managed(home, db, vm=True)
    with closing(MicroVM(db, (home / "owner").read_text(), cap=cfg["cap"], mode=VM,
                         assets=assets, limits=limits)) as service:
        if action == "serve":
            idle = cfg.get("vm_idle")
            if idle is not None:
                check(type(idle) is int and 2 <= idle <= 40, "Invalid VM sleep policy")
                service.idle, service.auto_wake = idle, True
            signing = os.environ.pop("VANDER_STATEMENT_HEX", None)
            with Server(service, cfg["port"], statement_key=bytes.fromhex(signing) if signing is not None else None) as server:
                print(f"Vander {VM} http://127.0.0.1:{server.server_port}", flush=True)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
        elif action == "drain":
            with service.tx() as conn:
                check(not conn.execute("SELECT 1 FROM boxes WHERE state!='TERMINATED'").fetchone()
                      and not conn.execute("SELECT 1 FROM jobs WHERE state NOT IN ('succeeded','failed')").fetchone(),
                      "Resolve unsettled or quarantined VMs before drain")
                conn.execute("UPDATE credentials SET revoked=1")
                conn.execute("UPDATE operations SET frames=NULL")
                service.audit(conn, "operator", "drain-vm", "cell")
        elif action == "export":
            export(service, args.destination)
        else:
            check(action in ("setup", "upgrade"), "Unsupported VM operation")
    if action in ("setup", "upgrade"):
        cfg["previous"] = None
        publish(home, cfg)


def operate(home, cfg, args, tmp):
    action = args.action
    db = database(home, cfg)
    mode = cfg["mode"]
    if action == "erase-credential":
        check(mode == VM, "Credential erasure requires VM backend")
    check(mode in MODES, "Unsupported backend")
    if mode != VM and (action == "rollback" or (action == "upgrade" and not args.from_v2)):
        return upgrade.transition(home, cfg, args, tmp, db, stage, verify, preflight, publish)
    if action != "setup":
        check(db.is_file() and not db.is_symlink(), "Missing database")
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            check(conn.execute("SELECT backend FROM profile").fetchall() == [(mode,)], "Backend mismatch")
        if mode == VM:
            check(action != "rollback" and cfg["active"]["sequence"] == cfg["highest"],
                  "VM cells require forward-only signed updates")
    if action in ("setup", "upgrade"):
        stage(home, cfg, args)
    release = cfg["active"]
    verify(cfg["key"], release)
    root = tmp / "release"
    upgrade.install(home, release, root, historical=mode != VM and action not in ("setup", "upgrade"))
    manage.ROOT = root
    sys.path.insert(0, str(root))
    from control.policy import Limits
    limits = Limits(**cfg["limits"])
    if mode == VM:
        return vm_action(home, cfg, args, tmp, db, limits)
    if action == "setup":
        check(not args.from_v2 or args.restore, "Supply a detached V2 backup and trusted digest")
        Service, _ = preflight(mode, tmp, limits)
        (home / "owner").write_text(secrets.token_urlsafe(48))
        if args.restore:
            source, sha = args.restore
            manage.snapshot(Path(source), db, sha, migrate_v2=args.from_v2)
        Service(db, (home / "owner").read_text(), cap=args.cap, mode=mode,
                bootstrap=not args.restore, limits=limits)
        publish(home, cfg)
        return
    check(db.is_file(), "Database missing")
    if action == "backup":
        manage.snapshot(db, args.destination)
        print(manage.checksum(args.destination))
        return
    if action == "upgrade":
        Service, _ = preflight(mode, tmp, limits)
        copy = tmp / "test.db"
        migrate = action == "upgrade" and args.from_v2
        if migrate:
            previous = cfg["previous"]
            verify(cfg["key"], previous)
            check(db.name == "data.db" and release["sequence"] == previous["sequence"] + 1,
                  "Only adjacent upgrades from the original cell")
            old = home / (previous["sha"] + ".zip")
            check(manage.checksum(old) == previous["sha"], "Prior package changed")
            with manage.zipfile.ZipFile(old) as package:
                check(package.getinfo("control/schema.sql").file_size < 65536, "Oversized schema")
                manage.check_v2(package.read("control/schema.sql"))
        manage.snapshot(db, copy, migrate_v2=migrate)
        Service(copy, secrets.token_hex(32), mode=mode, bootstrap=False, limits=limits).sweep()
        if migrate:
            cfg.update(database="data-v3.db", previous=None)
            manage.snapshot(copy, database(home, cfg))
        publish(home, cfg)
        print("Activated", release["sequence"])
        return
    if action == "serve":
        preflight(mode, tmp, limits)
    from control.service import Service
    from control.__main__ import Server
    service = Service(db, (home / "owner").read_text(), mode=mode, bootstrap=False, limits=limits)
    if action == "drain":
        from control.operator import drain
        drain(service)
    elif action == "export":
        export(service, args.destination)
    elif action == "serve":
        with Server(service, cfg["port"]) as server:
            print(f"Vander {mode} http://127.0.0.1:{server.server_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    elif action == "uninstall":
        manage.snapshot(db, tmp / "check.db")
        remove_managed(home, db)


def remove_managed(home, db, *, vm=False):
    managed = {"data.db", "lock", "owner", "cell.json", db.name}
    fences = home / (db.name + ".fences")
    files = list(home.iterdir())
    receipts = []
    if vm and fences in files:
        check(db.name == "data.db" and not fences.is_symlink() and fences.is_dir(), "Unexpected directory")
        receipts = list(fences.iterdir())
        check(all(not p.is_symlink() and p.is_file() and re.fullmatch(
              r"[0-9a-f]{32}\.(claim|fenced)", p.name) for p in receipts), "Unexpected receipt")
        files.remove(fences)
    check(all(p.is_file() and not p.is_symlink() and
              (p.name in managed or upgrade.managed(p.name) or re.fullmatch(r"[a-f0-9]{64}\.zip", p.name)) for p in files),
          "Unexpected files. Inspect before removal")
    for path in receipts:
        path.unlink()
    if vm and fences.exists():
        fences.rmdir()
    for path in files:
        if path.name != "lock":
            path.unlink()


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    for name in ("setup", "sign", "upgrade", "rollback", "serve", "diagnose", "health",
                 "backup", "export", "drain", "uninstall", "erase-credential"):
        p = sub.add_parser(name)
        if name != "sign":
            p.add_argument("home", type=Path)
        if name in ("sign", "setup", "upgrade"):
            p.add_argument("package", type=Path)
            p.add_argument("manifest", type=Path)
        if name == "sign":
            p.add_argument("private", type=Path)
            p.add_argument("sequence", type=int)
        if name in ("setup", "upgrade"):
            p.add_argument("--from-v2", action="store_true")
        if name == "setup":
            p.add_argument("public", type=Path)
            p.add_argument("--mode", choices=MODES, default="simulation")
            p.add_argument("--assets", type=Path, help="External pinned firecracker-dev assets")
            p.add_argument("--port", type=int, default=8787)
            p.add_argument("--cap", type=int, default=1000000)
            p.add_argument("--workers", type=int, default=1)
            p.add_argument("--vm-idle", type=int, choices=range(2,41), metavar="2..40")
            p.add_argument("--slots", type=int, default=2)
            p.add_argument("--seconds", type=int, default=3)
            p.add_argument("--retention", type=int, default=3600)
            p.add_argument("--restore", nargs=2, metavar=("BACKUP", "DIGEST"))
            p.add_argument("--guided", action="store_true")
        if name in ("setup", "erase-credential"):
            p.add_argument("--ledger", type=Path, required=name == "erase-credential")
            p.add_argument("--head", required=name == "erase-credential")
        if name == "erase-credential":
            p.add_argument("credential")
        if name in ("backup", "export"):
            p.add_argument("destination", type=Path)
        if name == "uninstall":
            p.add_argument("--delete-data", action="store_true", required=True)
    args = cli.parse_args()
    if args.action == "sign":
        return sign(args)
    home = args.home.absolute()
    check(not home.is_symlink(), "Use a private directory")
    if args.action == "setup":
        if args.guided:
            args.port = int(input(f"Loopback port [{args.port}] ") or args.port)
            args.mode = input(f"simulation, linux-dev or firecracker-dev [{args.mode}] ") or args.mode
            if not args.restore:
                args.cap = int(input(f"Demo task cap in micro-units [{args.cap}] ") or args.cap)
        check(1024 <= args.port <= 65535 and 500 <= args.cap <= 10**12, "Port or cap out of range")
        check(not home.exists(), "Choose a new installation directory")
        cfg = dict(key=args.public.read_bytes().hex(), highest=0, port=args.port, mode=args.mode,
                   limits=dict(workers=args.workers, slots=args.slots, seconds=args.seconds, retention=args.retention),
                   template="python-v1")
        check((args.mode == VM) == bool(args.assets), "Only firecracker-dev requires --assets")
        check(args.mode == VM or args.vm_idle is None, "Idle policy requires VM backend")
        restore_vm = args.mode == VM and args.restore is not None
        check((args.ledger is not None) == (args.head is not None) == restore_vm,
              "Supply --ledger and --head only for VM restore")
        if args.mode == VM:
            cfg.update(vm_idle=args.vm_idle, assets=str(args.assets.resolve(strict=True)), cap=args.cap, template="summary-v1")
        with tempfile.TemporaryDirectory(dir=home.parent) as tmp:
            candidate = Path(tmp) / "cell"
            candidate.mkdir(mode=0o700)
            operate(candidate, cfg, args, Path(tmp))
            candidate.rename(home)
        print("Ready. Protect owner and cell.json. Start with serve.")
        return
    if os.name == "posix":
        check(home.stat().st_uid == os.getuid() and home.stat().st_mode & 0o077 == 0, "Private home required")
    check((home / "cell.json").is_file(), "Installation missing")
    if args.action in ("health", "diagnose"):
        return diagnostics(home, json.loads((home / "cell.json").read_bytes()), args.action == "health")
    with exclusive(home):
        cfg = json.loads((home / "cell.json").read_bytes())
        upgrade.recover(home, cfg)
        with tempfile.TemporaryDirectory(dir=home.parent) as tmp:
            operate(home, cfg, args, Path(tmp))
    if args.action == "uninstall":
        (home / "lock").unlink()
        home.rmdir()


if __name__ == "__main__":
    main()
