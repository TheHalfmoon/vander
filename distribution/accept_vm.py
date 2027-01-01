"""Offline signed package drill on a trusted Linux lab host with separately staged assets."""
import argparse
import json
import os
from pathlib import Path
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

if __package__:
    from . import manage
else:
    import manage


def exercise(root, assets, package, setup_only):
    # Only use this checkout to build the archive and supply independently trusted bootstrap code.
    for name in ("manage.py", "cell.py"):
        shutil.copyfile(Path(__file__).with_name(name), root / name)
    shutil.copyfile(package, root / "release.zip")
    key = Ed25519PrivateKey.generate()
    (root / "private").write_bytes(key.private_bytes_raw())
    (root / "public").write_bytes(key.public_key().public_bytes_raw())
    del key
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    prefix = [sys.executable, "-I", "-B", "cell.py"]

    def cli(*args, reject=False):
        result = subprocess.run(prefix + list(args), cwd=root, timeout=40, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE if reject else None, text=True)
        if reject:
            manage.check(result.returncode != 0, "expected denial")
        else:
            result.check_returncode()
        return result.stdout.strip()

    # Build a distinct compatible predecessor by changing only a static UI asset.
    with zipfile.ZipFile(root / "release.zip") as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    files["web/style.css"] += b"\n/* previous development fixture */\n"
    manage.bundle(files, root / "previous.zip")
    cli("sign", "previous.zip", "1.json", "private", "1")
    cli("sign", "release.zip", "2.json", "private", "2")
    (root / "private").unlink()
    setup = ["public", "--port", port, "--mode", "firecracker-dev", "--assets", str(assets)]
    cli("setup", "node", "previous.zip", "1.json", *setup)
    cli("setup", "node", "previous.zip", "1.json", *setup, reject=True)
    installed = json.loads((root / "node/cell.json").read_text())
    owner = (root / "node/owner").read_text()
    manage.check(owner not in json.dumps(installed), "credential in config")
    def serve(home, package_name):
        digest = json.loads((root / home / "cell.json").read_text())["active"]["sha"]
        with subprocess.Popen(prefix + ["serve", home], cwd=root, stdout=subprocess.PIPE, text=True) as proc:
            try:
                manage.check(select.select([proc.stdout], [], [], 30)[0], "startup timeout")
                url = "http://127.0.0.1:" + port
                manage.check(proc.stdout.readline().strip() == "Vander firecracker-dev " + url, "startup failed")
                health = json.loads(cli("health", home))
                manage.check(health["http"] == "ok" and health["mode"] == "firecracker-dev", "health")
                cli("drain", home, reject=True)
                if not setup_only:
                    # Use only the verified local package for the client and controller.
                    client = root / ("client-" + home)
                    manage.install(root / package_name, client, digest)
                    code = """
import sys, os
sys.path.insert(0, os.environ['CLIENT_DIR'])
from firecracker import journey
from vander import Client
url = os.environ['VANDER_URL']
admin = Client(sys.stdin.readline().strip(),url)
key = admin.issue('demo','demo-task',ttl_s=180)
try:
    os.environ['VANDER_KEY'] = key['token']
    user = Client(key['token'],url)
    import json
    from pathlib import Path
    snapshot = Path("receipt.json")
    if os.environ["CELL"] == "restored":
        if user.receipt("demo-task") != json.loads(snapshot.read_text()):
            raise RuntimeError("historical receipt mismatch")
    journey()
    if os.environ["CELL"] == "node":
        snapshot.write_text(json.dumps(user.receipt("demo-task")))
finally:
    admin.revoke(key['id'])
"""
                    subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=root, timeout=80, check=True,
                                   input=(root / home / "owner").read_text() + "\n", text=True, env={"CLIENT_DIR": str(client / "clients"), "CELL": home, "VANDER_URL": url, "PATH": "/usr/bin:/bin"})
            finally:
                if proc.poll() is None:
                    proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    raise
            manage.check(proc.returncode == 0, "unexpected shutdown")
    serve("node", "previous.zip")
    config = root / "node/cell.json"
    config.write_text(json.dumps(dict(installed, mode="simulation")))
    cli("drain", "node", reject=True)
    config.write_text(json.dumps(installed))
    cli("drain", "node")
    sha = cli("backup", "node", "snapshot.db")
    cli("upgrade", "node", "release.zip", "2.json")
    cli("rollback", "node", reject=True)
    cli("upgrade", "node", "previous.zip", "1.json", reject=True)
    cli("setup", "restored", "release.zip", "2.json", *setup, "--restore", "snapshot.db", sha)
    manage.check(owner != (root / "restored/owner").read_text(), "owner not rotated")
    before = json.loads(cli("diagnose", "node"))
    after = json.loads(cli("diagnose", "restored"))
    for field in ("sandboxes", "net_u", "vm_samples", "mode", "sequence"):
        manage.check(before[field] == after[field], "restore mismatch")
    manage.check(before["sequence"] == 2 and (setup_only or before["vm_samples"] > 0), "journey missing")
    serve("restored", "release.zip")
    cli("drain", "restored")
    final = json.loads(cli("diagnose", "restored"))
    manage.check(final["sandboxes"].get("TERMINATED", 0) ==
                 before["sandboxes"].get("TERMINATED", 0) + int(not setup_only), "restored admission")
    for home in ("node", "restored"):
        cli("uninstall", home, "--delete-data")
        manage.check(not (root / home).exists(), "uninstall incomplete")
    print(json.dumps(dict(package_sha256=manage.checksum(package), previous_sha256=installed["active"]["sha"], guest_exercised=not setup_only,
                          samples=before["vm_samples"], net_u=before["net_u"], restored=True, removed=True)))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--assets", required=True, type=Path)
    cli.add_argument("--setup-only", action="store_true")
    source = cli.add_mutually_exclusive_group()
    source.add_argument("--package", type=Path, help="Independently verified trusted build only")
    source.add_argument("--working-tree", action="store_true", help="Development drill before staging only")
    args = cli.parse_args()
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        build = Path(tmp)
        archive = args.package
        if archive is None:
            files = ({name: (manage.ROOT / name).read_bytes() for name in manage.ALLOWED
                      if (manage.ROOT / name).is_file()} if args.working_tree else manage.tracked())
            archive = build / "archive.zip"
            manage.bundle(files, archive)
            manage.bundle(files, build / "repeat.zip")
            manage.check(manage.checksum(archive) == manage.checksum(build / "repeat.zip"), "package mismatch")
        vault = build / "private"
        vault.mkdir(mode=0o700)
        exercise(vault, args.assets.resolve(strict=True), archive, args.setup_only)
