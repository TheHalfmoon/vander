"""Offline signed package drill on a trusted Linux lab host with separately staged assets."""
import argparse
import json
import os
from pathlib import Path
import select
import shutil
import signal
import socket
import sqlite3
from contextlib import closing
import subprocess
import sys
import tempfile
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

if __package__:
    from . import deletion, manage
else:
    import deletion
    import manage


# Both clients receive a short-lived synthetic task key over a private pipe.
EDGE_CHECK = """
import json, sys
from playwright.sync_api import expect, sync_playwright
data = json.load(sys.stdin)
origin = data['url']
with sync_playwright() as engine:
    browser = engine.chromium.launch(channel='msedge', headless=True)
    page = browser.new_page(service_workers='block')
    page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
    page.set_default_timeout(5000)
    page.goto(origin + ('/?lang=ar#console' if data['receipt'] else '/#console'))
    find = page.locator
    expect(find('html')).to_have_attribute('dir', 'rtl' if data['receipt'] else 'ltr')
    find('#key').fill(data['key'])
    find('#connect button').click()
    expect(find('#mode')).to_have_text('firecracker-dev')
    row = find('#list button').filter(has_text=data['box'])
    expect(row).to_have_count(1)
    if data['receipt']:
        expect(row).to_contain_text('TERMINATED')
        find('#receipt').click()
        expect(find('#invoice')).to_be_visible()
        if json.loads(find('#invoice').text_content()) != data['receipt']:
            raise RuntimeError('browser settlement mismatch')
    else:
        row.click()
        expect(find('#box')).to_contain_text(data['box'])
        expect(find('#box')).to_contain_text('READY')
    browser.close()
"""

NODE_CHECK = """
import { Client } from './vander.ts'
import { readFileSync } from 'node:fs'
import { deepStrictEqual } from 'node:assert'
const data = JSON.parse(readFileSync(0, 'utf8'))
const client = new Client(data.key, data.url)
if (data.receipt) {
    deepStrictEqual(await client.receipt('trial'), data.receipt)
} else {
    deepStrictEqual((await client.inspect(data.box)).state, 'READY')
    deepStrictEqual(JSON.parse(await client.read(data.box,'data.json')), data.values)
}
"""

def exercise(root, assets, package, setup_only, desktop=False, predecessor=None, expected_digest=None, extended=False, edge_python=None):
    # Only use this checkout to build the archive and supply independently trusted bootstrap code.
    for name in ("manage.py", "cell.py", "upgrade.py"):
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

    if predecessor is not None:
        shutil.copyfile(predecessor, root / "previous.zip")
        manage.check(manage.checksum(root / "previous.zip") == expected_digest
                     and expected_digest != manage.checksum(root / "release.zip"), "invalid predecessor")
    else:
        with zipfile.ZipFile(root / "release.zip") as archive:
            files = {name: archive.read(name) for name in archive.namelist()}
        files["web/style.css"] += b"\n/* previous development fixture */\n"
        manage.bundle(files, root / "previous.zip")
    cli("sign", "previous.zip", "1.json", "private", "1")
    cli("sign", "release.zip", "2.json", "private", "2")
    cli("sign", "previous.zip", "3.json", "private", "3")
    # A valid release signature cannot authorize drift in trusted bootstrap inputs.
    with zipfile.ZipFile(root / "release.zip") as source, zipfile.ZipFile(root / "drift.zip","w") as target:
        for entry in source.infolist():
            raw = source.read(entry)
            if entry.filename == "supply/dev_assets.py":
                raw += b"# drift"
            target.writestr(entry, raw)
    cli("sign", "drift.zip", "drift.json", "private", "2")
    omissions = [name for name in manage.ORIGINS
                 if name.startswith("supply/notice-") or name.endswith("-proof.json")]
    manage.check(len(omissions) == 10, "publication inventory changed")
    with zipfile.ZipFile(root / "release.zip") as source:
        for i, omitted in enumerate(omissions):
            with zipfile.ZipFile(root / f"missing{i}.zip", "w") as target:
                for entry in source.infolist():
                    if entry.filename != omitted:
                        target.writestr(entry.filename, source.read(entry))
            cli("sign", f"missing{i}.zip", f"missing{i}.json", "private", "2")
    (root / "private").unlink()
    setup = ["public", "--workers", "2", "--slots", "3", "--seconds", "8", "--port", port, "--mode", "firecracker-dev", "--assets", str(assets)]
    if extended:
        manage.check(desktop and not setup_only, "extended requires the desktop exercise")
        setup.extend(["--vm-idle","8"])
    cli("setup", "node", "previous.zip", "1.json", *setup)
    cli("setup", "node", "previous.zip", "1.json", *setup, reject=True)
    installed = json.loads((root / "node/cell.json").read_text())
    owner = (root / "node/owner").read_text()
    manage.check(owner not in json.dumps(installed), "credential in config")
    def serve(home, package_name):
        digest = json.loads((root / home / "cell.json").read_text())["active"]["sha"]
        signing = os.urandom(32).hex()
        with subprocess.Popen(prefix + ["serve", home], cwd=root, env=dict(os.environ, VANDER_STATEMENT_HEX=signing), stdout=subprocess.PIPE, text=True) as proc:
            try:
                manage.check(select.select([proc.stdout], [], [], 30)[0], "startup timeout")
                url = "http://127.0.0.1:" + port
                manage.check(proc.stdout.readline().strip() == "Vander firecracker-dev " + url, "startup failed")
                health = json.loads(cli("health", home))
                manage.check(health["http"] == "ok" and health["mode"] == "firecracker-dev", "health")
                cli("drain", home, reject=True)
                if not setup_only:
                    # Use only the verified local package for the client and controller.
                    client = root / ("client-" + home + "-" + digest)
                    manage.install(root / package_name, client, digest)
                    if extended and package_name=="release.zip":
                        # No checkout or user Python search paths in the installed guest runner.
                        probe = subprocess.run(["systemd-run","--quiet","--user","--scope",
                            "-p","Delegate=yes","-p","RuntimeMaxSec=60s","-p","TimeoutStopSec=2s",
                            sys.executable,"-IB","-c",
                            "import sys,json,pathlib; sys.path.insert(0,sys.argv[1]); "
                            "from lab.node_guest import run; print(json.dumps(run(pathlib.Path(sys.argv[2]),'--drill')))",
                            str(client),str(assets)],cwd=client,check=True,timeout=75,stdout=subprocess.PIPE)
                        evidence = json.loads(probe.stdout)
                        manage.check(evidence["corruption_rejected"] and
                            [v["scores"] for v in evidence["trials"]]==[dict(node=n,python3=n) for n in (21,42,21)]
                            and all(v["reaped"] for v in evidence["trials"]),"installed catalog")
                    if desktop and home == "node":
                        # Start only the installed, digest-checked guest lab in its own bounded scope.
                        subprocess.run(["systemd-run", "--quiet", "--user", "--scope",
                            "-p", "Delegate=yes", "-p", "RuntimeMaxSec=60s", "-p", "TimeoutStopSec=2s",
                            sys.executable, "-IB", "-c",
                            "import sys; sys.path.insert(0,sys.argv[1]); from interactive.guest_check import check; check(sys.argv[2])",
                            str(client), str(assets)], cwd=client, check=True, timeout=70, stdout=subprocess.PIPE)
                    code = "EDGE_CHECK=" + repr(EDGE_CHECK) + "\nNODE_CHECK=" + repr(NODE_CHECK) + "\n" + """
import sys, os
sys.path.insert(0, os.environ['CLIENT_DIR'])
from firecracker import journey, summary, FIRST, SECOND, expected
from vander import Client
url = os.environ['VANDER_URL']
admin = Client(sys.stdin.readline().strip(),url)
import json, uuid
from pathlib import Path
sys.path.insert(0,str(Path(os.environ['CLIENT_DIR']).parent))
from control.evidence import verify
restoring = os.environ["CELL"] == "restored"
returned = os.environ["RETURNED"] == "1"
if not restoring:
    for route, fields in [('organizations',dict(org='team')),
                          ('projects',dict(org='team',project='measure')),
                          ('tasks',dict(org='team',project='measure',task='trial',agent='reviewer'))]:
        admin.request('POST','/'+route,body=dict(fields,cap_u=6000),key=uuid.uuid4().hex)
if not restoring:
    extra = admin.issue('measure','trial',scopes=['read'],ttl_s=180)
    admin.revoke(extra['id'])
key = admin.issue('measure','trial',scopes=['read','run','stop','files','fork'],ttl_s=180)
if not restoring:
    Path("erase-id").write_text(key["id"])
try:
    os.environ['VANDER_KEY'] = key['token']
    user = Client(key['token'],url)
    def compare(box, receipt=None):
        if not os.environ["EDGE_PYTHON"] or returned:
            return
        import subprocess
        payload = json.dumps(dict(key=key["token"],url=url,box=box,values=FIRST,receipt=receipt))
        for command in ([os.environ["NODE"],"--input-type=module","-e",NODE_CHECK],
                        [os.environ["EDGE_PYTHON"],"-BP","-c",EDGE_CHECK]):
            subprocess.run(command, input=payload, text=True, cwd=os.environ["CLIENT_DIR"],
                           env={"PATH":os.environ["PATH"]}, check=True, timeout=20)
    snapshot = Path("receipt.json")
    if restoring and user.receipt("trial") != json.loads(snapshot.read_text()):
        raise RuntimeError("historical receipt mismatch")
    opts = dict(task="trial", budget_u=2000, ttl_s=45, template="summary-v1")
    with user.sandbox(**opts) as parent:
        first = summary(user,parent,FIRST)
        if first != expected(FIRST,1):
            raise RuntimeError("first result")
        compare(parent)
        if restoring and not returned and os.environ["EXTENDED"]=="1":
            import time
            end = time.monotonic()+15
            while user.inspect(parent)["state"] != "PAUSED":
                if time.monotonic()>end:
                    raise RuntimeError("automatic sleep missing")
                time.sleep(.25)
            if summary(user,parent)!=first or user.inspect(parent)["state"]!="READY":
                raise RuntimeError("automatic wake lost memory")
        user.pause(parent)
        user.resume(parent)
        if summary(user,parent) != first:
            raise RuntimeError("resume continuity")
        if not restoring:
            user.pause(parent)
            child = user.fork(parent,**opts)["resource"]
            try:
                if summary(user,child) != first or summary(user,child,SECOND) != expected(SECOND,2):
                    raise RuntimeError("child checkpoint")
                sibling = user.fork(parent,**opts)["resource"]
                try:
                    if summary(user,sibling) != first or summary(user,sibling,[19]) != expected([19],2):
                        raise RuntimeError("sibling checkpoint")
                    if summary(user,child) != expected(SECOND,2) or summary(user,sibling) != expected([19],2):
                        raise RuntimeError("sibling isolation")
                finally:
                    user.stop(sibling)
                user.resume(parent)
                if summary(user,parent) != first or user.read(parent,"data.json") == user.read(child,"data.json"):
                    raise RuntimeError("write isolation")
            finally:
                user.stop(child)
        if not user.system().get("live_terminal"):
            raise RuntimeError("guest input unavailable")
        op = user.start(parent, ["pty-demo","live"], 8)
        stream = user.events(op["id"])
        if next(stream)["data"].strip() != "tty ready" or user.poll(op["id"])["status"] != "pending":
            raise RuntimeError("no output before completion")
        stream.close()
        user.terminal(op["id"],rows=31,cols=110)
        for command in ("sum","count","quit"):
            user.terminal(op["id"],input=command)
        frames = list(user.events(op["id"],after=1))
        if ([f["data"].strip() for f in frames] != ["size 31x110","21","3","bye",""]
                or frames[-1]["exit_code"] != 0 or summary(user,parent) != first):
            raise RuntimeError("guest terminal continuity")
    if restoring:
        from vander import APIError
        try:
            list(user.events(op["id"]))
        except APIError as error:
            if error.status != 410:
                raise
        else:
            raise RuntimeError("terminal survived stop")
    receipt = user.receipt("trial")
    compare(parent, receipt)
    proof = admin.request("GET","/tasks/trial/statement")
    if (verify(proof,"trial",bytes.fromhex(os.environ['SIGNING'])) != receipt['net_u']
            or len(receipt['attempts']) != (5 if returned else 4 if restoring else 3)
            or user.request('GET','/balance')['held_u'] != 0):
        raise RuntimeError("settlement mismatch")
    if not returned:
        snapshot.write_text(json.dumps(receipt))
finally:
    admin.revoke(key['id'])
"""
                    subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=root, timeout=80, check=True,
                                   input=(root / home / "owner").read_text() + "\n", text=True, env={"EDGE_PYTHON":str(edge_python or ""), "NODE":shutil.which("node") or "", "EXTENDED":str(int(extended)), "RETURNED": str(int(home=="restored" and package_name=="previous.zip")), "SIGNING": signing, "CLIENT_DIR": str(client / "clients"), "CELL": home, "VANDER_URL": url, "PATH": "/usr/bin:/bin"})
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
    head = deletion.initialize(root / "ledger.db")

    def digests(path):
        with closing(sqlite3.connect((root / path).as_uri() + "?mode=ro", uri=True)) as conn:
            return dict(conn.execute("SELECT id,digest FROM credentials"))

    if not setup_only:
        credential = (root / "erase-id").read_text()
        previous = digests("snapshot.db")
        manage.check(len(previous) >= 2 and len(previous[credential]) == 64, "credential fixture")
        head = cli("erase-credential", "node", credential, "--ledger", "ledger.db", "--head", head)
        previous[credential] = "erased/" + credential
        manage.check(digests("node/data.db") == previous, "erasure failed")
    cli("upgrade", "node", "drift.zip", "drift.json", reject=True)
    manage.check(json.loads((root / "node/cell.json").read_text()) == installed, "drift changed active release")
    for i in range(len(omissions)):
        cli("upgrade", "node", f"missing{i}.zip", f"missing{i}.json", reject=True)
        manage.check(json.loads(config.read_text()) == installed, "incomplete upgrade changed release")
    cli("upgrade", "node", "release.zip", "2.json")
    cli("rollback", "node", reject=True)
    cli("upgrade", "node", "previous.zip", "1.json", reject=True)
    cli("setup", "restored", "release.zip", "2.json", *setup, "--restore", "snapshot.db", sha,
        "--ledger", "ledger.db", "--head", head)
    if not setup_only:
        manage.check(digests("restored/data.db") == previous, "credential resurrection or data loss")
    manage.check(owner != (root / "restored/owner").read_text(), "owner not rotated")
    before = json.loads(cli("diagnose", "node"))
    after = json.loads(cli("diagnose", "restored"))
    for field in ("sandboxes", "net_u", "vm_samples", "mode", "sequence"):
        manage.check(before[field] == after[field], "restore mismatch")
    manage.check(before["sequence"] == 2 and (setup_only or before["vm_samples"] > 0), "journey missing")
    serve("restored", "release.zip")
    cli("drain", "restored")
    if not setup_only:
        with closing(sqlite3.connect(root / "restored/data.db")) as db:
            count, retained = db.execute("SELECT count(*),count(frames) FROM operations WHERE action='terminal'").fetchone()
            manage.check(count == 2 and retained == 0, "retained terminal history")
    final = json.loads(cli("diagnose", "restored"))
    manage.check(final["sandboxes"].get("TERMINATED", 0) ==
                 before["sandboxes"].get("TERMINATED", 0) + int(not setup_only), "restored admission")
    # Authorize a return to earlier code without rewinding the database or sequence.
    cli("upgrade", "restored", "previous.zip", "3.json")
    cli("upgrade", "restored", "release.zip", "2.json", reject=True)
    rollback = json.loads(cli("diagnose", "restored"))
    manage.check(rollback["sequence"] == 3 and all(rollback[k] == final[k]
                 for k in ("sandboxes", "vm_samples", "net_u")), "rollback lost history")
    if not setup_only:
        serve("restored", "previous.zip")
        cli("drain", "restored")
        with closing(sqlite3.connect(root / "restored/data.db")) as db:
            totals = db.execute("SELECT count(*),count(frames) FROM operations WHERE action='terminal'").fetchone()
            manage.check(totals == (3, 0), "rollback retained terminal history")
        manage.check(digests("restored/data.db")[credential] == previous[credential], "rollback resurrection")
        final = json.loads(cli("diagnose", "restored"))
        manage.check(final["sandboxes"] == {"TERMINATED": 5}, "rollback admission")
    for home in ("node", "restored"):
        cli("uninstall", home, "--delete-data")
        manage.check(not (root / home).exists(), "uninstall incomplete")
    print(json.dumps(dict(package_sha256=manage.checksum(package), previous_sha256=installed["active"]["sha"], rejected_omissions=len(omissions), external_predecessor=predecessor is not None, rollback_admission=not setup_only, guest_exercised=not setup_only, desktop=desktop,
                          samples=before["vm_samples"], net_u=before["net_u"], restored=True, removed=True, shared_browser_sdk=bool(edge_python), installed_catalog=extended, idle_wake=extended, signed_return=True, guest_pty=not setup_only, sandbox_states=final["sandboxes"])))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--assets", required=True, type=Path)
    profiles = cli.add_mutually_exclusive_group()
    profiles.add_argument("--setup-only", action="store_true")
    profiles.add_argument("--desktop", action="store_true", help="Also exercise the installed private X11 microVM")
    source = cli.add_mutually_exclusive_group()
    source.add_argument("--package", type=Path, help="Independently verified trusted build only")
    source.add_argument("--working-tree", action="store_true", help="Development drill before staging only")
    cli.add_argument("--extended",action="store_true",help="Require installed catalog and automatic sleep with --desktop")
    cli.add_argument("--previous", type=Path, help="Trusted compatible earlier development package")
    cli.add_argument("--previous-digest", help="Independently retained SHA-256 of earlier package")
    cli.add_argument("--edge-python", type=Path, help="Trusted Windows Python with Playwright via WSL interop")
    args = cli.parse_args()
    if args.edge_python and (not args.extended or not args.edge_python.is_absolute()
                             or not args.edge_python.is_file() or not shutil.which("node")):
        cli.error("shared browser requires --extended, absolute Python and Node 24")
    if (args.previous is None) != (args.previous_digest is None):
        cli.error("supply both predecessor and digest")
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
        exercise(vault, args.assets.resolve(strict=True), archive, args.setup_only, args.desktop, args.previous, args.previous_digest, args.extended, args.edge_python)
