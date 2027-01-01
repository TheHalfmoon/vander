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
        for name in ("manage.py", "cell.py"):
            shutil.copyfile(Path(__file__).with_name(name), self.root / name)
        key = Ed25519PrivateKey.generate()
        (self.root / "private").write_bytes(key.private_bytes_raw())
        (self.root / "public").write_bytes(key.public_key().public_bytes_raw())
        files = {x: (manage.ROOT / x).read_bytes() for x in manage.ALLOWED if (manage.ROOT / x).is_file()}
        for version in (1, 2):
            files["README.md"] += b"\nrevision\n"
            manage.bundle(files, self.root / f"{version}.zip")
            self.cli("sign", f"{version}.zip", f"{version}.json", "private", str(version))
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
