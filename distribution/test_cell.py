"""Offline bootstrap from a directory containing only trusted scripts and release inputs."""
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

if __package__:
    from . import manage
else:
    import manage


class Cell(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("manage.py", "cell.py", "upgrade.py"):
            shutil.copyfile(Path(__file__).with_name(name), self.root / name)
        key = Ed25519PrivateKey.generate()
        (self.root / "private").write_bytes(key.private_bytes_raw())
        (self.root / "public").write_bytes(key.public_key().public_bytes_raw())
        files = {x: (manage.ROOT / x).read_bytes() for x in manage.ALLOWED if (manage.ROOT / x).is_file()}
        for version in (1, 2):
            files["README.md"] += b"\nrevision\n"
            manage.bundle(files, self.root / f"{version}.zip")
            self.cli("sign", f"{version}.zip", f"{version}.json", "private", str(version))
        files["control/schema.sql"] = manage.schema_sql(True).encode()
        manage.bundle(files, self.root / "legacy.zip")
        self.cli("sign", "legacy.zip", "legacy.json", "private", "1")
        (self.root / "private").unlink()

    def cmd(self, *args):
        return [sys.executable, "-I", "-B", "cell.py", *args]

    def cli(self, *args, ok=True, answers=""):
        result = subprocess.run(self.cmd(*args), cwd=self.root, input=answers, text=True,
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode == 0, ok, (args, result.stdout, result.stderr))
        return result.stdout.strip()

    def test_lifecycle(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.cli("setup", "home", "1.zip", "1.json", "public", "--guided", answers=f"{port}\n\n\n")
        server = subprocess.Popen(self.cmd("serve", "home"), cwd=self.root,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            self.assertIn(str(port), server.stdout.readline())
            self.assertEqual(json.loads(self.cli("health", "home"))["http"], "ok")
            self.cli("drain", "home", ok=False)
        finally:
            server.terminate()
            server.wait(timeout=10)
            server.stdout.close()
        self.cli("drain", "home")
        sha = self.cli("backup", "home", "backup.db")
        self.cli("setup", "recovered", "2.zip", "2.json", "public", "--restore", "backup.db", sha)
        self.assertNotEqual((self.root / "home/owner").read_bytes(), (self.root / "recovered/owner").read_bytes())
        self.cli("export", "recovered", "report.jsonl")
        rows = [json.loads(x) for x in (self.root / "report.jsonl").read_text().splitlines()]
        self.assertIn("tasks", {row["table"] for row in rows})
        self.assertNotIn("credentials", {row["table"] for row in rows})
        self.cli("upgrade", "home", "2.zip", "2.json")
        self.assertEqual(json.loads(self.cli("diagnose", "home"))["sequence"], 2)
        self.cli("rollback", "home")
        self.assertEqual(json.loads(self.cli("diagnose", "home"))["sequence"], 1)
        self.cli("upgrade", "home", "2.zip", "2.json", ok=False)
        self.cli("uninstall", "home", ok=False)
        self.cli("uninstall", "home", "--delete-data")
        self.assertFalse((self.root / "home").exists())

    def test_adjacent(self):
        from contextlib import closing
        import sqlite3
        sys.path.insert(0, str(manage.ROOT))
        from control.service import Service
        from control.operator import drain
        from control.evidence import archive
        from control.store import Problem
        old = self.root / "legacy.db"
        owner = "a" * 64
        service = Service(old, owner)
        token = service.request("POST", "/v1/keys", owner, dict(
            project="demo", task="demo-task", scopes=["run"], ttl_s=600), "key")[1]["token"]
        box = service.request("POST", "/v1/sandboxes", token, dict(
            task="demo-task", template="python-v1", ttl_s=600, budget_u=500), "start")[1]["resource"]
        service.request("POST", "/v1/sandboxes/"+box+"/commands", token,
                        dict(argv=["pwd"], timeout_s=1), "pwd", '"1"')
        drain(service)
        # Produce the exact historical schema with a non-zero synthetic debit.
        with closing(sqlite3.connect(old)) as db:
            db.execute("DROP VIEW postings")
            for table in ("credits", "statements", "deliveries", "movements"):
                db.execute("DROP TABLE " + table)
            manage.validate_db(db, legacy=True)
            ledger = db.execute("SELECT * FROM journal ORDER BY id").fetchall()
        sha = manage.checksum(old)
        args = ("setup", "home", "2.zip", "2.json", "public", "--from-v2", "--restore")
        for i, sql in enumerate(("UPDATE credentials SET revoked=0",
                                 "UPDATE boxes SET state='READY'",
                                 "CREATE TABLE unexpected(id)",
                                 "INSERT INTO journal SELECT 'refund/test',box,day,0,0,-1,'refund' FROM journal LIMIT 1")):
            bad = self.root / f"bad{i}.db"
            shutil.copyfile(old, bad)
            with closing(sqlite3.connect(bad)) as db:
                db.execute(sql)
                db.commit()
            self.cli(*args, bad.name, manage.checksum(bad), ok=False)
            self.assertFalse((self.root / "home").exists())
        self.cli(*args, old.name, sha)
        self.assertEqual(manage.checksum(old), sha)
        new = self.root / "home/data.db"
        with closing(sqlite3.connect(new)) as db:
            manage.validate_db(db)
            self.assertEqual(db.execute("SELECT * FROM journal ORDER BY id").fetchall(), ledger)
            self.assertEqual(db.execute("SELECT revoked FROM credentials").fetchall(), [(1,)])
        with self.assertRaisesRegex(Problem, "HISTORY"):
            archive(Service(new, owner, bootstrap=False), "demo-task", b"x"*32)
        self.cli("rollback", "home", ok=False)
        # Managed legacy fixture. The historical release itself predates this launcher.
        home = self.root / "managed"
        home.mkdir(mode=0o700)
        legacy = json.loads((self.root / "legacy.json").read_bytes())
        cfg = json.loads((self.root / "home/cell.json").read_bytes())
        cfg.update(active=legacy, highest=1)
        (home / "cell.json").write_text(json.dumps(cfg))
        shutil.copyfile(old, home / "data.db")
        shutil.copyfile(self.root / "legacy.zip", home / (legacy["sha"]+".zip"))
        self.cli("upgrade", "managed", "2.zip", "2.json", "--from-v2")
        self.assertEqual(manage.checksum(home / "data.db"), sha)
        self.assertEqual(json.loads(self.cli("diagnose", "managed"))["net_u"], 12)
        self.cli("backup", "managed", "updated.db")
        self.cli("rollback", "managed", ok=False)

    def test_reject_tamper(self):
        altered = json.loads((self.root / "1.json").read_bytes())
        altered["sequence"] = 3
        (self.root / "bad.json").write_text(json.dumps(altered))
        self.cli("setup", "home", "1.zip", "bad.json", "public", ok=False)
        self.cli("setup", "home", "1.zip", "2.json", "public", ok=False)
        self.assertFalse((self.root / "home").exists())
        self.cli("setup", "home", "1.zip", "1.json", "public")
        next((self.root / "home").glob("*.zip")).write_bytes(b"changed")
        self.cli("drain", "home", ok=False)


if __name__ == "__main__":
    unittest.main()
