"""Offline signed score catalog in a disposable, unprivileged Firecracker lab."""
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from builds import catalog
from builds.catalog_release import PUBLIC, SIGNATURE
from supply.provenance import verify_assets
from . import initrd, smoke

RUNTIMES = ("node", "python3")
# Distinct from production and default guest pins. Keys are (Node version, Python version).
IMAGES = {
    (1, 1): "e804b568b2659e811f5e9a203b574bfcae3b2d66250e19ca5633a8d1f818a348",
    (1, 2): "04f2f1f3a0a43a9c1df7f9dbfb960b2c308f8521c598bd8f1dbcca71a6d094f7",
    (2, 1): "704b1cf7d888ff8b8f548b7cac020b86e1800228cceba5ff3ed31b1d5da160b8",
    (2, 2): "67985140c63a4627ad9a98438f647528ce8b80e43e03896942565e880f5208df",
}


def selected(db):
    """Return one consistent snapshot. No database text becomes a command."""
    Ed25519PublicKey.from_public_bytes(PUBLIC).verify(SIGNATURE, catalog.manifest())
    rows = db.execute("SELECT runtime,current,payload FROM templates ORDER BY runtime LIMIT 3").fetchall()
    if tuple(row[0] for row in rows) != RUNTIMES:
        raise PermissionError("expected both installed templates")
    versions = {}
    for runtime, version, payload in rows:
        if catalog._package(runtime, version)[1] != payload:
            raise PermissionError("unapproved package bytes")
        versions[runtime] = version
    return versions


def build(work, versions):
    """Build only catalog-approved binaries and fixed payloads, outside the checkout."""
    files = work / "files"
    (files / "app").mkdir(parents=True)
    (files / "usr/lib/python3.14/lib-dynload").mkdir(parents=True)
    header = []
    for runtime in RUNTIMES:
        name, payload = catalog._package(runtime, versions[runtime])
        (files / "app" / name).write_bytes(payload)
        for dep, pin in catalog.PINS[runtime].items():
            staged = files / dep.lstrip("/")
            if staged.exists():
                smoke.require(smoke.digest(staged) == pin, "incompatible runtime dependencies")
                staged.unlink()
        catalog._stage(files, runtime)
        args = ["/usr/bin/" + runtime, *catalog._COMMAND[runtime]]
        header.append("static char *const " + runtime + "[] = {" +
                      ",".join(map(json.dumps, args)) + ",NULL};")
    (work / "approved.h").write_text("\n".join(header) + "\n", encoding="ascii")
    binary = work / "init"
    subprocess.run(["/usr/bin/gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Os",
                    "-static", "-no-pie", "-s", "-Wl,--build-id=none", "-I", work, "-o", binary,
                    Path(__file__).with_name("node_init.c").resolve()],
                   check=True, timeout=10, env={"PATH": "/usr/bin:/bin", "LANG": "C"})
    paths = sorted(path.relative_to(files).as_posix() for path in files.rglob("*"))
    for name in paths:
        path = files / name
        path.chmod(0o444 if name.startswith("app/") else 0o555)
        os.utime(path, (0, 0))
    image = work / "initrd"
    with image.open("xb") as stream:
        stream.write(initrd._archive(binary.read_bytes()))
        stream.flush()
        subprocess.run(["/usr/bin/cpio", "--null", "-o", "-H", "newc", "--owner=0:0",
                        "--reproducible", "--quiet"], cwd=files, env={"LANG": "C"},
                       input=("\0".join(paths) + "\0").encode(), stdout=stream,
                       check=True, timeout=10)
    image.chmod(0o400)
    result = smoke.digest(image)
    if result != IMAGES[tuple(versions[r] for r in RUNTIMES)]:
        raise PermissionError("unrecognized development image")
    return result


def trial(scope, assets, db):
    versions = selected(db)
    nonce = secrets.token_hex(16)
    report = dict(versions=versions, production=False, guest_mib=512)
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="vander-score-") as directory:
        work = Path(directory)
        smoke.stage(assets/"firecracker", work/"firecracker",
                    smoke.LOCK["members"]["firecracker-v1.19.0-x86_64"], True)
        smoke.stage(assets/"vmlinux", work/"kernel", smoke.ELF_PIN)
        report["image_sha256"] = build(work, versions)
        before = smoke.clean(scope)["cpu_stat"]["usage_usec"]
        start = time.monotonic_ns()
        with smoke.instance(scope, work, "score", nonce, report) as guest:
            guest._send("PUT", "/machine-config", dict(vcpu_count=1, mem_size_mib=512, smt=False))
            guest._send("PUT", "/boot-source", dict(kernel_image_path="kernel", initrd_path="initrd",
                        boot_args="console=ttyS0,115200 reboot=k panic=1 pci=off quiet rdinit=/init vander.nonce="+nonce))
            guest._send("PUT", "/actions", dict(action_type="InstanceStart"))
            guest.state("Running")
            guest.wait()
            report["ready_us"] = smoke.elapsed(start)
            results = re.findall(r"^CATALOG_RESULT (\w+) (\d+)\r?$", guest.console.read_text(), re.M)
            smoke.require(results == [(r, str(21*versions[r])) for r in RUNTIMES], "guest result")
            report["scores"] = {r: int(value) for r, value in results}
        final = smoke.clean(scope)
        smoke.require(final["pids_current"] == 0, "leaked VMM task")
        report.update(cpu_us=final["cpu_stat"]["usage_usec"]-before,
                      scope_peak_bytes=final["memory_peak_bytes"])
    smoke.require(not work.exists(), "staging retained")
    return report


def drill(scope, assets):
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        store = catalog.Catalog(Path(tmp)/"db", PUBLIC, catalog.manifest(), SIGNATURE)
        try:
            results = []
            for action in ("install", "upgrade", "rollback"):
                for runtime in RUNTIMES:
                    if action == "rollback":
                        store.rollback(runtime)
                    else:
                        version = 1 if action == "install" else 2
                        getattr(store, action)(runtime, version, catalog._package(runtime, version)[0])
                results.append(dict(trial(scope, assets, store.db), action=action))
            with store.db:
                store.db.execute("UPDATE templates SET payload=X'00' WHERE runtime='node'")
            try:
                selected(store.db)
            except PermissionError:
                return dict(trials=results, corruption_rejected=True)
            raise RuntimeError("accepted corrupted package")
        finally:
            store.close()


def run(assets, database):
    smoke.bounded_unit()
    verify_assets(assets, require_modules=False)
    available = int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())[1])
    smoke.require(available >= 2*1024*1024, "low memory")
    smoke.require(shutil.disk_usage("/tmp").free > 768*smoke.MIB, "low storage")
    with smoke.delegated() as scope:
        if database == "--drill":
            return drill(scope, assets)
        db = sqlite3.connect(Path(database).resolve(strict=True).as_uri()+"?mode=ro", uri=True)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            return trial(scope, assets, db)
        finally:
            db.close()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: python3 -B -m lab.node_guest ASSETS CATALOG_DB|--drill")
    print(json.dumps(run(Path(sys.argv[1]).resolve(), sys.argv[2])))
