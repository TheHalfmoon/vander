"""Offline installation and recovery regression tests. Run directly with Python -B."""
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

if __package__:
    from . import manage
else:
    import manage

sys.path.insert(0, str(manage.ROOT))
from control.service import Service


class Delivery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.d = Path(folder.name)
        self.db = self.d / "lab.db"
        self.owner = secrets.token_hex(32)
        self.service = Service(self.db, self.owner)

    def test_drained_terminal_script(self):
        from control.terminal import install
        with self.service.tx() as db:
            install(db)
            db.execute("UPDATE profile SET backend='linux-dev'")
        backup = self.d / "terminal-backup"
        subprocess.run([sys.executable, "-IB", str(manage.ROOT / "distribution/manage.py"),
                        "backup", self.db, backup], cwd=self.d, check=True, stdout=subprocess.PIPE)
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute("SELECT * FROM terminal_inputs").fetchall(), [])

    def test_required_members_are_packaged(self):
        self.assertFalse(manage.REQUIRED - manage.ALLOWED)
        self.assertIn("lab/guardian.py", manage.REQUIRED)

    def test_reproducible_upgrade_and_rollback(self):
        files = {x: (manage.ROOT / x).read_bytes() for x in manage.ALLOWED
                 if (manage.ROOT / x).is_file()}
        a, b = self.d / "a.zip", self.d / "b.zip"
        manage.bundle(files, a)
        manage.bundle(files, b)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        with self.assertRaises(ValueError):
            manage.bundle(dict(files, **{"../outside": b""}), self.d / "unsafe")
        with self.assertRaises(ValueError):
            manage.install(a, self.d / "invalid", "bad")
        manage.install(a, self.d / "old", manage.checksum(a))
        subprocess.run([sys.executable,'-B','docs/vander/verify.py'],cwd=self.d/'old',check=True)
        files["README.md"] += b"\nUpdated lab version\n"
        upgrade = self.d / "upgrade.zip"
        manage.bundle(files, upgrade)
        manage.install(upgrade, self.d / "new", manage.checksum(upgrade))
        with self.assertRaises(FileExistsError):
            manage.install(a, self.d / "old", manage.checksum(a))
        for release in ("old", "new", "old"):
            subprocess.run([sys.executable, "-B", "-c",
                            "from control.service import Service; import secrets,sys; "
                            "s=Service(sys.argv[1], secrets.token_hex(32)); s.sweep()",
                            str(self.db)], cwd=self.d / release, check=True)

    def test_custom_drain(self):
        import os,json
        from control.store import DEFAULT,Problem
        prices=dict(DEFAULT,tariff='custom',cpu_u_per_hour=30000)
        cfg=self.d/'prices.json'
        cfg.write_text(json.dumps(prices))
        path=self.d/'custom.db'
        service=Service(path,self.owner,prices=prices)
        token=service.request('POST','/v1/keys',self.owner,dict(
            project='demo',task='demo-task',ttl_s=600,scopes=['run']),'issue')[1]['token']
        service.request('POST','/v1/sandboxes',token,dict(
            task='demo-task',ttl_s=600,template='python-v1',budget_u=500),'create')
        subprocess.run([sys.executable,'-B','-m','control.operator','--prices',str(cfg),'drain'],
            env=dict(os.environ,VANDER_DB=str(path),VANDER_OWNER=self.owner),cwd=manage.ROOT,check=True)
        with self.assertRaisesRegex(Problem,'AUTH'):
            service.request('GET','/v1/balance',token)
        manage.snapshot(path,self.d/'drained')

    def test_restore(self):
        self.service.request("POST", "/v1/keys", self.owner, dict(
            project="demo", task="demo-task", ttl_s=600, scopes=["read"]), "issue")
        archive = self.d / "backup"
        restored = self.d / "restored"
        manage.snapshot(self.db, archive)
        with self.assertRaises(ValueError):
            manage.snapshot(archive, restored, "bad")
        self.assertFalse(restored.exists())
        manage.snapshot(archive, restored, manage.checksum(archive))
        with self.assertRaises(ValueError):
            manage.snapshot(archive, self.db, manage.checksum(archive))
        for path, expected in [(self.db, 0), (archive, 0), (restored, 1)]:
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT revoked FROM credentials").fetchall(), [(expected,)])

    def test_ancestor_reconciliation(self):
        token=self.service.request("POST","/v1/keys",self.owner,dict(
            project="demo",task="demo-task",ttl_s=600,scopes=["run","stop"]),"issue")[1]["token"]
        box=self.service.request("POST","/v1/sandboxes",token,dict(
            template="python-v1",task="demo-task",ttl_s=600,budget_u=500),"create")[1]["resource"]
        path="/v1/sandboxes/"+box
        self.service.request("POST",path+"/commands",token,dict(argv=["pwd"],timeout_s=1),"exec",'"1"')
        self.service.request("DELETE",path,token,key="stop")
        manage.snapshot(self.db,self.d/"valid")
        with self.service.tx() as db:
            db.execute("UPDATE budgets SET spent=0 WHERE id='project/demo'")
        with self.assertRaisesRegex(ValueError,"Scope mismatch"):
            manage.snapshot(self.db,self.d/"invalid")

    def test_denies_inconsistent_backup(self):
        for sql in ("UPDATE budgets SET held=5", "CREATE TABLE unexpected(k TEXT)"):
            with closing(sqlite3.connect(self.db)) as db:
                db.execute(sql)
                db.commit()
            with self.assertRaises(ValueError):
                manage.snapshot(self.db, self.d / "invalid")
            self.assertFalse((self.d / "invalid").exists())



class Inventory(unittest.TestCase):
    def test_origins_and_members(self):
        import hashlib
        files = {x: (manage.ROOT / x).read_bytes() for x in manage.ALLOWED if (manage.ROOT / x).is_file()}
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "release.zip"
            manage.bundle(files, archive)
            digest = manage.checksum(archive)
            inventory = manage.inventory(archive, digest)
            self.assertEqual(inventory, manage.inventory(archive, digest))
            expected = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
            self.assertEqual({f["name"]: f["hashes"][0]["content"] for f in inventory["components"]}, expected)
            with self.assertRaises(ValueError):
                manage.inventory(archive, "0"*64)
            for path in manage.ORIGINS:
                with self.subTest(path=path), self.assertRaises(ValueError):
                    manage.validate({**files, path: files[path] + b"!"})
                with self.subTest(removed=path), self.assertRaises(ValueError):
                    manage.validate({name: raw for name, raw in files.items() if name != path})


if __name__ == "__main__":
    unittest.main()
