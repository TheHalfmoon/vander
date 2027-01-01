"""Offline, dependency-free release and recovery for the local simulator only."""
import argparse
import hashlib
import io
import os
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from contextlib import closing, nullcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {
    "": ".gitattributes README.md LICENSE NOTICE go.mod",
    "docs/vander": "README.md api.json architecture.md bench.md bench.py build.py corruption.py dashboard.html decision.json economics.md failure.json handoff.md inputs.json journey.json journey.py journey.ts manifest.txt model.py orders.json orders.md product.md race.sh race.sql rea.md receipt.json requirements.json results.md review.md sources.md tests.py trust.md verify.py view.txt",
    "engineering": "v2.md quick.json README.md linux.json load.py load.json fifo.json",
    "runner": "__init__.py worker.py README.md test_worker.py bench.py",
    "control": "guest_terminal.py terminal.py test_terminal.py ledger_scan.py test_ledger_scan.py incidents.py test_incidents.py sleep.py vault.py test_sleep.py test_vault.py intervals.py test_intervals.py test_metered.py grants.py test_grants.py dispatch.py witness.py test_witness.py test_pty.py pool.py policy.py reuse.py team.py test_team.py cross.py evidence.py pg_measure.py pg_measure.sh roles.sql jobs.py test_measured.py __init__.py __main__.py schema.sql service.py linux.py bench_linux.py operator.py test_operator.py store.py test_service.py accept.py postgres.sh",
    "clients": "terminal.test.ts test_terminal.py README.md e2e.py e2e.ts mcp_stdio.py sdk.test.ts test_clients.py vander.py vander.ts",
    "edge": "__init__.py stream.py test_stream.py netns.py netns_probe.py test_netns.py gateway.py test_gateway.py test_vm_gateway.py policy.py preboot.md test_policy.py",
    "enterprise": "__init__.py pg_identity.py oidc.py test_oidc.py provider.py test_provider.py bridge.py test_bridge.py README.md",
    "byoc": "README.md __init__.py operator.py test_operator.py",
    "builds": "__init__.py policy.py test_policy.py catalog.py catalog_release.py catalog_pins.py test_catalog.py",
    "interactive": "guest.py guest_check.py guest_image.py recording.py test_recording.py desktop.py desktop.c test_desktop.py session.ts session.test.ts live.py live_check.py viewer.js viewer.html __init__.py README.md browser_check.py session.py test_session.py",
    "migration": "README.md adapter.py test_adapter.py golden.json sdk_capture.py sdk_check.py sdk-lock.json sdk-wire.json test_sdk.py",
    "snapshots": "client.py README.md __init__.py store.py test_store.py",
    "commercial": "reconcile.py test_reconcile.py webhook.py test_webhook.py handoff.py test_handoff.py README.md adapter.py test_adapter.py",
    "runtime": "jailer.py jailer_test.py contract.py coordinator.py guardian.py test_coordinator.py trial.py watch.py firecracker.py guest.py qualification.py test_firecracker.py __init__.py adapter.py fleet.py host.py meter.py test_runtime.py",
    "supply/firecracker": "contract.json LICENSE NOTICE README.md",
    "supply": "trial.md update_contract.py hardware.md __init__.py components.lock.json launch-review.md origin.py origin_test.py",
    "economics": "support.py prices.py README.md cases.json optimize.py test_optimize.py",
    "web": "index.html app.js style.css accept.py overview.html overview.js overview.css cross_vm.py check_overview.py check_terminal.py",
    "distribution": "upgrade.py test_upgrade.py cell.py test_cell.py README.md manage.py test_release.py accept_vm.py",
    "lab": "__init__.py portable.py test_portable.py guardian.py test_guardian.py test_pre_stage.py checkpoint.py test_template.py account.py cell.py deadline.py guest.c initrd.py kernel.json payload.py scope.py series.py smoke.py test_account.py test_cell.py test_payload.py test_scope.py test_series.py test_smoke.py",
    "clients/testdata": "journey.json firecracker.jsonl",
}
GROUPS["control"] += " custody.py test_custody.py test_wake_recovery.py pg_grants.py test_pg_grants.py resource_intervals.py test_resource_intervals.py"
GROUPS["control/migrations"] = "005_grants.sql 001_up.sql 001_down.sql 002_scope.sql 002_down.sql 003_dispatch.sql 003_down.sql 004_identity.sql"
GROUPS["control"] += " owners.py migration.py test_replica.py wire.py test_wire.py admin.py test_admin.py microvm.py test_microvm.py recovery.py test_recovery.py contention.py go_fixture.py operations.go operations_test.go reserve_integration_test.go"
GROUPS["clients"] += " firecracker.py firecracker.ts firecracker_accept.py test_firecracker.py journey.py journey.ts journey_test.go"
GROUPS["supply"] += " dev_assets.py dev_modules.py test_dev_assets.py test_dev_modules.py"
GROUPS["runtime"] += " upstream_memory.py upstream_memory_test.py upstream_LICENSE"
GROUPS["supply"] += " provenance.py inventory.py runtime.spdx.json notices.txt test_provenance.py"
GROUPS["distribution"] += " deletion.py test_deletion.py"
GROUPS["builds"] += " volume.py test_volume.py"
GROUPS["migration"] += " sdk_live.py test_sdk_live.py"
GROUPS["runtime"] += " capabilities.py placement.py deploy.py test_capabilities.py test_placement.py test_deploy.py"
GROUPS["byoc"] += " provider.py test_provider.py"
GROUPS["supply"] += " readiness.py test_readiness.py"
GROUPS["supply"] += " ubuntu_archive.py notice_audit.py link_audit.py test_link_audit.py test_notice_audit.py test_ubuntu_archive.py"
GROUPS["supply"] += " link-proof.json notice-anes-LICENSE-APACHE.txt notice-anes-LICENSE-MIT.txt notice-crates.txt notice-register.json notice-vhost-LICENSE-BSD-3-Clause.txt notice-vhost-LICENSE.txt notice-winapi-LICENSE-APACHE.txt notice-winapi-LICENSE-MIT.txt ubuntu-proof.json"
GROUPS["supply/firecracker"] += " THIRD-PARTY"
# V8 development tools remain opt-in. Historic compatible archives omit them.
GROUPS["clients"] += " catalog_guest.py test_catalog_guest.py"
GROUPS["lab"] += " node_guest.py node_init.c test_node_guest.py"
GROUPS["edge"] += " guest_grant.py guest_network.py test_guest_network.py"
GROUPS["interactive"] += " takeover.py test_takeover.py enrolled.py test_enrolled.py"
GROUPS["commercial"] += " stripe_sandbox.py test_stripe_sandbox.py"
GROUPS["byoc"] += " rehearsal.py test_rehearsal.py"
GROUPS["distribution"] += " domain.py test_domain.py"
GROUPS["builds"] += " guest_volume.py guest_volume_init.c guest_volume_worker.py test_guest_volume.py"
GROUPS["runtime"] += " guest_dispatch.py test_guest_dispatch.py fleet_install.py test_fleet_install.py"
GROUPS["supply"] += " patch_session.py test_patch_session.py"
GROUPS["control"] += " test_sibling_loss.py"
ALLOWED = {(Path(prefix) / name).as_posix() for prefix, names in GROUPS.items() for name in names.split()}
REQUIRED = {"control/pg_grants.py", "control/migrations/005_grants.sql", "control/terminal.py","control/incidents.py", "lab/portable.py", "control/sleep.py", "control/vault.py", "control/intervals.py", "control/grants.py", "control/__init__.py", "control/__main__.py", "control/schema.sql",
            "control/service.py", "control/store.py", "web/index.html", "web/app.js",
            "web/style.css", "distribution/manage.py", "clients/vander.py",
            "clients/vander.ts", "README.md", "engineering/README.md", "engineering/v2.md", "engineering/quick.json", "engineering/linux.json", "control/operator.py","control/jobs.py","control/team.py","runner/worker.py","control/pool.py","control/policy.py","distribution/cell.py","supply/firecracker/contract.json","supply/firecracker/LICENSE","supply/firecracker/NOTICE"} | {x for x in ALLOWED if x.startswith("docs/vander/")}


REQUIRED.update({"distribution/deletion.py", "distribution/upgrade.py", "supply/provenance.py", "supply/runtime.spdx.json", "supply/notices.txt",
                 "supply/firecracker/THIRD-PARTY", "runtime/upstream_memory.py", "runtime/upstream_LICENSE",
                 "web/check_overview.py", "web/overview.html", "web/overview.css", "web/overview.js",
                 "control/microvm.py", "control/owners.py", "control/wire.py", "control/recovery.py", "supply/dev_assets.py", "supply/dev_modules.py",
                 "lab/__init__.py", "lab/guardian.py", "lab/checkpoint.py", "lab/cell.py", "lab/guest.c", "lab/initrd.py", "lab/kernel.json",
                 "lab/payload.py", "lab/scope.py", "lab/smoke.py", "lab/deadline.py", "clients/firecracker.py",
                 "supply/origin.py", "supply/components.lock.json", "runtime/firecracker.py", "runtime/contract.py"})


def check(ok, message):
    if not ok:
        raise ValueError(message)


def tracked():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT)

    files = {}
    for entry in git("ls-files", "-s", "-z").split(b"\0"):
        if not entry:
            continue
        metadata, raw = entry.split(b"\t", 1)
        name = raw.decode()
        if name not in ALLOWED:
            continue
        mode, oid, stage = metadata.split()
        check(mode in (b"100644", b"100755") and stage == b"0", "Invalid index entry")
        files[name] = oid
    # One Git process also avoids paying WSL mount traversal once per member.
    raw = subprocess.check_output(["git", "cat-file", "--batch"], cwd=ROOT,
                                  input=b"".join(oid + b"\n" for oid in files.values()))
    stream = io.BytesIO(raw)
    for name, expected in files.items():
        oid, kind, size = stream.readline().split()
        check(oid == expected and kind == b"blob" and size.isdigit(), "Unexpected Git object")
        data = stream.read(int(size))
        check(len(data) == int(size) and stream.read(1) == b"\n", "Truncated Git object")
        files[name] = data
    check(not stream.read(1), "Extra Git response")
    return files


# These independent pins live in the trusted bootstrap. Updates require a reviewed bootstrap.
ORIGINS = {
    "supply/link-proof.json": "4c1c7e9782fe85cad1edcf1b4f5d4ea75c86f0170d54c3c9ea670f940d14386f",
    "supply/notice-anes-LICENSE-APACHE.txt": "a60eea817514531668d7e00765731449fe14d059d3249e0bc93b36de45f759f2",
    "supply/notice-anes-LICENSE-MIT.txt": "23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3",
    "supply/notice-crates.txt": "d485350b5f7f2a49ef3ac40f1d04445f1b2364652349c764a60201c993325c5c",
    "supply/notice-register.json": "2386b6472f36139808c02d8c4176e02a90325d1768f36091ed3c7b93ef65b5d2",
    "supply/notice-vhost-LICENSE-BSD-3-Clause.txt": "384d909ea26750484e9b5f088aad6de12a900d62a3fe89b05d29768f639c028d",
    "supply/notice-vhost-LICENSE.txt": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "supply/notice-winapi-LICENSE-APACHE.txt": "b40930bbcf80744c86c46a12bc9da056641d722716c378f5659b9e555ef833e1",
    "supply/notice-winapi-LICENSE-MIT.txt": "5b19674a1db628a475850a131956ed49521b744e3dda8f5a94141f9aba681219",
    "supply/ubuntu-proof.json": "e4387d9f8b45a7c93591a03a67ea2c8104cd1f3da2c0cf01a66db3819f61b999",
    "supply/dev_modules.py": "a7e15b4ecc51a3938a8a3ef6ca79e26f3372c05b93ce7c29edb2a78a1f413c63",
    "supply/dev_assets.py": "7be8e2a7f6803dd478f8b5e28a81049bc62089341638438bb1d0a9b40073443f",
    "lab/guest.c": "3f710f9c5338dc3041a51fa0637e151cdd8611caeae198ac0ff0945d431ef5f5",
    "lab/initrd.py": "3c5f5305f3b6bae33be53f24f6482ec012286a670deb93fdc89628e7592abd64",
    "supply/firecracker/THIRD-PARTY": "a6d3ebd1c2f37d4fd83d0676621f695fc0cc2d8c6e646cdbb831b46e0650c208",
    "supply/notices.txt": "47cfe73da09fc6f88a740a94a188e437f6c375008b0a8b86412a422e5a66551a",
    "supply/provenance.py": "29643c42cfed7f7b79e8fb205fc25903afd1fa333679e0214e8437fe834928f1",
    "supply/runtime.spdx.json": "ee002bae37b1342231c71dd98cf32f97781a6484206a2aa1f112ad002215d545",
    "runtime/upstream_LICENSE": "b4ef1bf811cb4095229fb86b574199e467c78f0ac4078cf8be62189e1fbd0818",
    "supply/firecracker/LICENSE": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "supply/firecracker/NOTICE": "0f443af83ca8226c7ec44e2ade3a09fa3eed8c9b923b6c014b6d439816b6f1c2",
    "supply/firecracker/contract.json": "6ff0bcf9766435728d60400ca1c30a8ba2429c55881b2bf63aa84f2f2dc9d868",
    "supply/components.lock.json": "bd777c3ba6395983e3b56c2da5339c25280f9a168f89af97c75bd76d5de9fe09",
    "lab/kernel.json": "b88663c79b24c1526e0086c1ab2884e829b7fcf79ff39faeb23992201a9533ef",
}


def validate(files):
    check(REQUIRED <= set(files) <= ALLOWED, "Missing or unexpected package member")
    for name, pin in ORIGINS.items():
        check(hashlib.sha256(files.get(name, b"")).hexdigest() == pin, "Origin mismatch " + name)
    check(sum(map(len, files.values())) <= 16 << 20, "Oversized source package")


def bundle(files, output):
    validate(files)
    with zipfile.ZipFile(output, "x") as z:
        for name in sorted(files):
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, files[name])


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def members(package, expected):
    with package.open("rb") as stream:
        data = stream.read(20 << 20)
    check(len(data) < 20 << 20 and hashlib.sha256(data).hexdigest() == expected, "Package digest mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        check(len(set(names)) == len(names) and set(names) <= ALLOWED, "Invalid paths")
        check(sum(e.file_size for e in z.infolist()) <= 16 << 20, "Size limit")
        files = {name: z.read(name) for name in names}
    validate(files)
    return files


def inventory(package, expected):
    """Deterministic CycloneDX file inventory of a digest-verified development release."""
    files = members(package, expected)
    def hashes(value):
        return [{"alg": "SHA-256", "content": value}]
    components = []
    for path, data in sorted(files.items()):
        item = {"type": "file", "name": path, "bom-ref": "file:" + path,
                "hashes": hashes(hashlib.sha256(data).hexdigest())}
        if path.startswith("supply/firecracker/") and path != "supply/firecracker/README.md":
            item["externalReferences"] = [{"type": "vcs", "url":
                "https://github.com/firecracker-microvm/firecracker/tree/2877ca690fcb45557ec9322bd5cca36a5883d941"}]
        if path in ("runtime/upstream_memory.py", "runtime/upstream_memory_test.py", "runtime/upstream_LICENSE"):
            item["externalReferences"] = [{"type": "vcs", "url":
                "https://github.com/e2b-dev/runtime/tree/c775685f83091842c5887ef5a14116efda6a157b"}]
        components.append(item)
    product = {"type": "application", "name": "Vander development cell",
               "bom-ref": "sha256:" + expected, "version": expected, "hashes": hashes(expected)}
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": product}, "components": components}


def install(package, dest, expected):
    files = members(package, expected)
    dest.mkdir(mode=0o700)
    for name, data in files.items():
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)


V2_SCHEMA = "6866310273bfe4f6acfe80c3b325d5296a64fbe6ced8338708a60a84077fcb8f"


def check_v2(schema):
    check(hashlib.sha256(schema.replace(b"\r\n", b"\n")).hexdigest() == V2_SCHEMA,
          "Expected ef1b262 schema")


def schema_sql(legacy=False):
    sql = (ROOT / "control/schema.sql").read_text("utf8")
    if legacy:
        added = tuple("CREATE TABLE IF NOT EXISTS " + name + " " for name in
                      ("movements", "credits", "statements", "deliveries"))
        sql = "".join(line for line in sql.splitlines(True)
                      if not line.startswith(added + ("CREATE VIEW IF NOT EXISTS postings ",)))
        check_v2(sql.encode())
    return sql


def initialize(db, legacy=False):
    db.executescript(schema_sql(legacy))
    tables = ("journal", "samples", "audit")
    if not legacy:
        tables += ("movements", "statements", "credits")
    for table in tables:
        for action in ("UPDATE", "DELETE"):
            db.execute(f"CREATE TRIGGER IF NOT EXISTS locked_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable'); END")


def validate_db(db, legacy=False, vm=False):
    db.execute("PRAGMA trusted_schema=OFF")
    check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Damaged database")
    check(not db.execute("PRAGMA foreign_key_check").fetchall(), "Dangling reference")
    with closing(sqlite3.connect(":memory:")) as fixture:
        initialize(fixture, legacy)
        if vm:
            from control.microvm import SCHEMA
            fixture.executescript(SCHEMA)
            for action in ("UPDATE", "DELETE"):
                fixture.execute(f"CREATE TRIGGER locked_vm_{action} BEFORE {action} ON vm_samples BEGIN SELECT RAISE(ABORT,'immutable'); END")
            if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='ledger_scan'").fetchone():
                from control.ledger_scan import install
                install(fixture)
        terminal = not legacy and db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='terminal_inputs'").fetchone()
        if terminal:
            from control.terminal import install as install_terminal
            install_terminal(fixture)
        sql = "SELECT type,name,sql FROM sqlite_schema ORDER BY type,name"
        expected = fixture.execute(sql).fetchall()
        actual = db.execute(sql).fetchall()
        if vm and actual != expected:
            # Additive appeal authorization. Absence disables appeals until migration.
            if not any(r[1] == "incident_appeals" for r in actual):
                expected = [r for r in expected if r[1] not in (
                    "incident_appeals", "sqlite_autoindex_incident_appeals_1")]
            if not any(r[1] in ("incidents","incident_sessions","incident_scope") for r in actual):
                expected = [r for r in expected if r[1] not in (
                    "incidents","incident_sessions","incident_scope",
                    "sqlite_autoindex_incidents_1","sqlite_autoindex_incident_sessions_1")]
        if vm and actual != expected:
            # V6 drained cells predate the additive guardian table. No live
            # session can cross this boundary, even with an old schema.
            expected = [row for row in expected if row[1] != "vm_guardians"
                        and row[1] != "sqlite_autoindex_vm_guardians_1"]
        check(actual == expected, "Schema mismatch")
        if terminal:
            check(db.execute("SELECT backend FROM profile").fetchall()==[("firecracker-dev" if vm else "linux-dev",)]
                  and not db.execute("SELECT 1 FROM terminal_inputs").fetchone(), "Drain terminal sessions")
    check(db.execute("SELECT count(*) FROM settings WHERE id=1").fetchone()[0], "Missing tariff")
    if vm:
        check(db.execute("SELECT backend FROM profile").fetchall() == [("firecracker-dev",)], "VM backend required")
        check(not db.execute("""SELECT 1 FROM jobs WHERE state NOT IN ('succeeded','failed') OR payload IS NOT NULL
                              UNION ALL SELECT 1 FROM credentials WHERE revoked!=1""").fetchone(), "Drain VM credentials and jobs")
        check(not db.execute("""SELECT 1 FROM boxes b LEFT JOIN vm_sessions v ON v.box=b.id
            WHERE v.box IS NULL OR NOT EXISTS (SELECT 1 FROM vm_samples s JOIN journal j ON j.box=s.box
            WHERE s.box=b.id AND s.action='stop' AND s.pids=0 AND j.reason='firecracker-dev'
            AND s.cpu=j.cpu AND s.ram=j.ram AND s.n=(SELECT max(n) FROM vm_samples WHERE box=b.id))""").fetchone(),
            "Missing VM settlement evidence")
    if legacy:
        check(not db.execute("SELECT 1 FROM credentials WHERE revoked!=1").fetchone(), "Drain credentials first")
        check(not db.execute("""SELECT 1 FROM journal WHERE debit<0 OR reason='refund'
                              OR id LIKE 'refund/%'""").fetchone(), "Legacy refunds require manual reconciliation")
        check(not db.execute("""SELECT 1 FROM jobs WHERE state NOT IN ('succeeded','failed')
                              OR payload IS NOT NULL UNION ALL SELECT 1 FROM sleepers""").fetchone(),
              "Legacy work unfinished")
    check(not db.execute("SELECT 1 FROM boxes WHERE state!='TERMINATED' OR hold_day IS NOT NULL").fetchone(),
          "Drain and terminate all sandboxes first")
    check(not db.execute("SELECT 1 FROM budgets WHERE held!=0 OR spent<0 OR spent>cap").fetchone(),
          "Unsettled balances")
    check(not db.execute("""SELECT 1 FROM boxes b LEFT JOIN budgets u ON u.id='box/'||b.id
                         WHERE u.id IS NULL OR spent!=COALESCE(
                         (SELECT sum(debit) FROM journal WHERE box=b.id AND debit>0),0)""").fetchone(),
          "Journal mismatch")
    from collections import Counter
    import json
    prices=json.loads(db.execute('SELECT config FROM settings').fetchone()[0])
    totals=Counter()
    for box,task,agent,project,org in db.execute(
            'SELECT b.id,t.id,t.agent,t.project,t.org FROM boxes b JOIN tasks t ON b.task=t.id'):
        scopes=['box/'+box,'task/'+task,'agent/'+agent,'project/'+project,'org/'+org,'wallet/'+org]
        for day,cpu,ram,gross,net in db.execute(
                'SELECT day,sum(cpu),sum(ram),sum(max(debit,0)),sum(debit) FROM journal WHERE box=? GROUP BY day',(box,)):
            storage = db.execute("SELECT storage FROM vm_samples WHERE box=? ORDER BY n DESC LIMIT 1",
                                 (box,)).fetchone()[0] if vm else 0
            expected=(cpu*1024*prices['cpu_u_per_hour']+ram*prices['ram_u_per_gib_hour']+
                      storage*prices['stored_u_per_gib_hour'])//(3600000000*1024)
            check(gross==expected and net>=0,'Tariff mismatch')
            for name in scopes+['period/'+org+'/'+day,'period/'+org+'/'+day[:7]]:
                totals[name]+=net if name.startswith('wallet/') else gross
    actual=dict(db.execute('SELECT id,spent FROM budgets'))
    check(set(totals)<=set(actual) and all(totals[k]==v for k,v in actual.items()),'Scope mismatch')
    check(not db.execute('SELECT 1 FROM files UNION ALL SELECT 1 FROM operations WHERE frames IS NOT NULL').fetchone(),
          'Workspace data remains')


def snapshot(source, dest, expected=None, *, migrate_v2=False, vm=False, ledger=None, head=None):
    check(not (vm and migrate_v2), "Cannot convert an existing backend to a VM cell")
    check(source.is_file() and not source.is_symlink(), "Regular file required")
    check(not dest.exists() and not dest.is_symlink(), "Destination must be new")
    check(not any(Path(str(dest) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")),
          "Database sidecar exists at destination")
    guard = nullcontext()
    if vm and expected is not None:
        check(ledger is not None and head, "VM restore requires deletion ledger and trusted head")
        from distribution.deletion import recovery
        guard = recovery(ledger, head, expected)
    else:
        check(ledger is None and head is None, "Ledger only applies to VM restore")
    with guard as replay, tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        candidate = Path(tmp) / "candidate.sqlite"
        if expected is not None:
            detached = Path(tmp) / "detached.sqlite"
            shutil.copyfile(source, detached)
            check(checksum(detached) == expected, "Backup digest mismatch")
            check(not any(Path(str(source) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")),
                  "Expected detached backup")
            source = detached
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(candidate)) as db:
                src.backup(db)
                if migrate_v2:
                    validate_db(db, legacy=True)
                    initialize(db)
                validate_db(db, vm=vm)
                if expected is not None:
                    with db:
                        db.execute("UPDATE credentials SET revoked=1")
                    if replay is not None:
                        replay(db)
                    validate_db(db, vm=vm)
        os.chmod(candidate, 0o600)
        os.link(candidate, dest)  # Atomic, no overwrite. Requires hard link support.


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT))
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    cmd = parser.add_subparsers(dest="action", required=True)
    cmd.add_parser("bundle").add_argument("dest", type=Path)
    for name in ["install", "backup", "restore", "inventory"]:
        p = cmd.add_parser(name)
        p.add_argument("source", type=Path)
        p.add_argument("dest", type=Path)
        if name != "backup":
            p.add_argument("digest")
    a = parser.parse_args()
    if a.action == "bundle":
        bundle(tracked(), a.dest)
    elif a.action == "inventory":
        import json
        report = inventory(a.source, a.digest)
        with a.dest.open("x", encoding="utf8", newline="\n") as output:
            json.dump(report, output, indent=2)
            output.write("\n")
    elif a.action == "install":
        install(a.source, a.dest, a.digest)
    else:
        snapshot(a.source, a.dest, getattr(a, "digest", None))
    print("Installed" if a.action == "install" else checksum(a.dest))
