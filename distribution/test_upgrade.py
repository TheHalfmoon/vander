"""Offline adjacent-release canary. Requires the pinned V6 Git object and Python 3.11+."""
from contextlib import closing
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

if __package__:
    from . import manage, upgrade
else:
    import manage, upgrade

BASE = "3e515666f63af4190d6528424002cdfa91fa6da2"

POPULATE = """
import sys
sys.path.insert(0,sys.argv[1])
from pathlib import Path
from control.operator import drain
from control.service import Service
s = Service(Path(sys.argv[2]), Path('home/owner').read_text(), bootstrap=False)
token = s.request('POST','/v1/keys',s.owner,dict(project='demo',task='demo-task',
                  scopes=['run'], ttl_s=600), 'key')[1]['token']
box = s.request('POST','/v1/sandboxes',token,dict(task='demo-task',template='python-v1',
                ttl_s=600,budget_u=500),'start')[1]['resource']
s.request('POST','/v1/sandboxes/'+box+'/commands',token,dict(argv=['pwd'],timeout_s=1),'pwd','"1"')
drain(s)
"""

# Interrupt only this disposable bootstrap process, never add a crash hook to shipped code.
CRASH = """
import os,sys
def offline(event, args):
    if event.startswith("socket."):
        os._exit(87)
sys.addaudithook(offline)
sys.path.insert(0,os.getcwd())
import cell
side=sys.argv.pop(1)
original=cell.publish
def interrupt(home,cfg):
    if side=='after':
        original(home,cfg)
    os._exit(86)
cell.publish=interrupt
cell.main()
"""


class Adjacent(unittest.TestCase):
    def cli(self, *args, previous=False, status=0, crash=None):
        script = "old/distribution/cell.py" if previous else "cell.py"
        cmd = ["-c", CRASH, crash] if crash else [script]
        result = subprocess.run([sys.executable, "-I", "-B", *cmd, *args], cwd=self.root,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, status, (args, result.stdout, result.stderr))
        return result.stdout

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        for name in ("manage.py", "cell.py", "upgrade.py"):
            shutil.copyfile(Path(__file__).with_name(name), self.root / name)
        raw = subprocess.check_output(["git", "archive", "--format=zip", BASE], cwd=manage.ROOT)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            archive.extractall(self.root / "old")
        subprocess.run([sys.executable, "-I", "-B", "-c",
                        "import sys;sys.path.insert(0,'old/distribution');import manage as m;"
                        "m.bundle({n:(m.ROOT/n).read_bytes() for n in m.ALLOWED if (m.ROOT/n).is_file()},"
                        "m.ROOT.parent/'old.zip')"], cwd=self.root, check=True, timeout=30)
        self.assertEqual(manage.checksum(self.root / "old.zip"), upgrade.V6)
        files = {n: (manage.ROOT/n).read_bytes() for n in manage.ALLOWED if (manage.ROOT/n).is_file()}
        manage.bundle(files, self.root / "new.zip")
        key = Ed25519PrivateKey.generate()
        (self.root / "private").write_bytes(key.private_bytes_raw())
        (self.root / "public").write_bytes(key.public_key().public_bytes_raw())
        self.cli("sign", "old.zip", "old.json", "private", "6", previous=True)
        self.cli("sign", "new.zip", "new.json", "private", "7")
        self.cli("setup", "home", "old.zip", "old.json", "public", previous=True)
        self.forward = "upgrade", "home", "new.zip", "new.json"

    def cfg(self):
        return json.loads((self.home / "cell.json").read_bytes())

    def report(self):
        return json.loads((self.home / "migration.json").read_bytes())

    def db(self):
        return self.home / self.cfg().get("database", "data.db")

    def rows(self):
        with closing(sqlite3.connect(self.db())) as conn:
            return [conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                    for table in ("journal", "audit", "budgets", "credentials")]

    def test_interrupted_populated_roundtrip(self):
        subprocess.run([sys.executable, "-I", "-B", "-c", POPULATE, "old", str(self.db())],
                       cwd=self.root, check=True, timeout=30)
        before = self.rows()
        self.assertTrue(before[0] and before[-1])
        source = self.db()
        digest = manage.checksum(source)
        self.cli(*self.forward, crash="before", status=86)
        self.cli("backup", "home", "recovered.db")
        self.assertEqual(self.report()["result"], "recovered-aborted")
        self.assertEqual(self.cfg()["highest"], 6)
        self.assertEqual(manage.checksum(source), digest)
        self.cli(*self.forward, crash="after", status=86)
        self.cli("backup", "home", "migrated.db")
        self.assertEqual(self.report()["result"], "recovered-committed")
        self.assertEqual(self.report()["destination"], "local-file")
        self.assertEqual(self.report()["journal_rows"], len(before[0]))
        self.assertEqual(self.rows(), before)
        self.assertNotEqual(source, self.db())
        with closing(sqlite3.connect(self.db())) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone(), (7,))
        # Run the historical backup reader against the actual migrated generation.
        self.cli("sign", "old.zip", "fresh.json", "private", "7", previous=True)
        self.cli("setup", "historical", "old.zip", "fresh.json", "public", "--restore",
                 "migrated.db", manage.checksum(self.root / "migrated.db"), previous=True)
        report = json.loads(self.cli("diagnose", "historical", previous=True))
        self.assertGreater(report["net_u"], 0)
        self.cli("drain", "home")
        latest = self.rows()
        self.assertNotEqual(latest[1], before[1])
        self.cli("rollback", "home")
        self.assertEqual(self.rows(), latest)
        self.assertEqual(manage.checksum(source), digest)
        self.assertEqual(self.cfg()["highest"], 7)
        self.assertEqual(self.cfg()["active"]["sequence"], 6)
        with closing(sqlite3.connect(self.db())) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone(), (0,))
        self.cli("export", "home", "rollback.jsonl")
        self.cli(*self.forward, status=1)
        self.cli("uninstall", "home", "--delete-data")

    def test_report_write_errors(self):
        script = """
import sys,os
sys.path.insert(0,os.getcwd())
import cell, upgrade
phase, repeat = sys.argv[1:3]
del sys.argv[1:3]
original = upgrade._write
sync = os.fsync
def broken(fd):
    raise OSError('private-secret')
def write(home, record):
    if record['phase']==phase and (repeat=='always' or 'failure' not in record):
        os.fsync = broken
    try:
        original(home,record)
    finally:
        os.fsync = sync
upgrade._write = write
cell.main()
"""
        for phase in ("source", "target", "complete"):
            for repeat in ("once", "always"):
                with self.subTest(phase=phase, repeat=repeat):
                    copy = self.root / (phase + repeat)
                    shutil.copytree(self.home, copy)
                    p = subprocess.run([sys.executable, "-I", "-B", "-c", script, phase, repeat,
                                        "upgrade", copy.name, "new.zip", "new.json"],
                                       cwd=self.root, text=True, capture_output=True, timeout=30)
                    self.assertNotEqual(p.returncode, 0)
                    outcome = "committed" if phase == "complete" else "failed"
                    self.assertIn("Migration " + outcome + " during " + phase, p.stderr)
                    for secret in ("private-secret", str(copy)):
                        self.assertNotIn(secret, p.stderr)
                    self.assertFalse((copy/"migration.json.next").exists())
                    cfg = json.loads((copy/"cell.json").read_bytes())
                    self.assertEqual(cfg["highest"], 7 if phase == "complete" else 6)
                    if repeat == "always" and phase != "source":
                        retry = subprocess.run([sys.executable, "-I", "-B", "-c",
                            script.replace("record['phase']==phase", "True"), phase, repeat,
                            "backup", copy.name, copy.name+".db"], cwd=self.root, text=True,
                            capture_output=True, timeout=30)
                        self.assertNotEqual(retry.returncode, 0)
                        self.assertIn("Migration recovery unavailable", retry.stderr)
                        self.assertNotIn(str(copy), retry.stderr)
                        self.assertNotIn("private-secret", retry.stderr)
                        self.assertFalse((self.root/(copy.name+".db")).exists())
                    self.cli("backup", copy.name, copy.name+".db")
                    report = copy/"migration.json"
                    if repeat == "always" and phase == "source":
                        self.assertFalse(report.exists())
                    else:
                        expected = outcome if repeat == "once" else (
                            "recovered-committed" if phase == "complete" else "recovered-aborted")
                        self.assertEqual(json.loads(report.read_bytes())["result"], expected)

    def test_refusal_and_redaction(self):
        original = self.cfg()
        self.cli("setup", "unsafe", "old.zip", "old.json", "public", status=1)
        self.cli("sign", "new.zip", "gap.json", "private", "9")
        self.cli("upgrade", "home", "new.zip", "gap.json", status=1)
        self.assertEqual(self.report()["phase"], "target")
        self.cli("upgrade", "home", "new.zip", "private-secret.json", status=1)
        report = json.dumps(self.report())
        for secret in ("private-secret", str(self.root), original["key"], (self.home/"owner").read_text()):
            self.assertNotIn(secret, report)
        with closing(sqlite3.connect(self.db())) as conn:
            conn.execute("PRAGMA user_version=99")
        self.cli(*self.forward, status=1)
        self.assertEqual(self.report()["phase"], "snapshot")
        # Signed but unrecognized old archive may not borrow the V6 exception.
        with zipfile.ZipFile(self.root / "old.zip", "a") as bundle:
            bundle.writestr("unknown", b"unreviewed")
        self.cli("sign", "old.zip", "unknown.json", "private", "6")
        altered = json.loads((self.root / "unknown.json").read_bytes())
        shutil.copyfile(self.root / "old.zip", self.home / (altered["sha"] + ".zip"))
        (self.home / "cell.json").write_text(json.dumps(dict(original, active=altered)))
        self.cli(*self.forward, status=1)
        self.assertEqual(self.report()["phase"], "source")
        self.assertEqual(self.report()["result"], "failed")
        self.assertEqual(self.cfg()["highest"], 6)


if __name__ == "__main__":
    unittest.main()
