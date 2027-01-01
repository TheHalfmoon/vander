"""No guest required. Use the real codec, descriptor handoff and controller death boundary."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "linux", "Linux snapshot references")
class Portable(unittest.TestCase):
    def setUp(self):
        from . import portable as p
        self.p = p
        self.enterContext(patch.object(p.smoke, "RAM", 2))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(
            dir="/tmp", prefix="vander-cell-")))
        self.store = self.root / "store"
        self.store.mkdir(mode=0o700)
        self.state = self.root / "state"
        self.memory = self.root / "memory"
        self.state.write_bytes(b"private VM metadata" * 100)
        self.memory.write_bytes(os.urandom(2 * p.CHUNK))
        for member in self.state, self.memory:
            member.chmod(0o600)
        self.ref = dict(version=1, root=str(self.root), nonce="a"*32, tick=102,
                        hashes=[p.smoke.digest(path) for path in (self.state, self.memory)])
        self.key = os.urandom(32)
        self.sid, self.image = "b"*32, "f"*64
        self.args = self.store, self.sid, self.key
        self.file = self.store / (self.sid + ".sleep")

    def save(self):
        return self.p.save(*self.args, self.ref, self.image, binding="original")

    def restore(self):
        return self.p.restore(*self.args, self.image, binding="original")

    def test_restart_and_removal(self):
        stored = self.save()
        self.assertEqual(stored, self.file.stat().st_size)
        self.assertFalse(self.file.stat().st_mode & 0o077)
        encoded = self.file.read_bytes()
        self.assertNotIn(self.state.read_bytes(), encoded)
        self.assertNotIn(self.memory.read_bytes()[:64], encoded)
        self.assertNotIn(self.key, encoded)
        with self.assertRaises(FileExistsError):
            self.save()
        self.state.unlink()
        self.memory.unlink()
        # Import in a different process, then use the same handoff as the guardian.
        with self.restore() as ref:
            result = subprocess.run([sys.executable, "-B", "-c", """
from lab import checkpoint, smoke
from pathlib import Path
from types import SimpleNamespace
import sys, json, tempfile
with tempfile.TemporaryDirectory() as work:
    cell = SimpleNamespace(files=[Path(work) / name for name in ("state", "memory")])
    checkpoint.adopt(cell, json.load(sys.stdin))
    print(json.dumps([cell.nonce, cell.tick, [smoke.digest(path) for path in cell.files]]))
"""], input=json.dumps(ref), text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), [self.ref["nonce"], 102, self.ref["hashes"]])
        for fd in ref["fds"]:
            with self.assertRaises(OSError):
                os.fstat(fd)
        self.p.remove(self.store, self.sid)
        self.p.remove(self.store, self.sid)
        with self.assertRaises(FileNotFoundError), self.restore():
            self.fail()

    def test_reject_corrupt_and_rebound(self):
        self.save()
        for key, image, binding in ((self.key, self.image, "other"),
                                    (os.urandom(32), self.image, "original"),
                                    (self.key, "0"*64, "original")):
            with self.assertRaises(ValueError), self.p.restore(
                    self.store, self.sid, key, image, binding=binding):
                self.fail()
        other = "c"*32
        self.file.rename(self.store / (other + ".sleep"))
        with self.assertRaises(ValueError), self.p.restore(
                self.store, other, self.key, self.image, binding="original"):
            self.fail()
        (self.store / (other + ".sleep")).rename(self.file)
        encoded = self.file.read_bytes()
        for data in (b"", encoded[:-1], encoded+b"x",
                     encoded[:70]+bytes([encoded[70]^1])+encoded[71:],
                     encoded[:-1]+bytes([encoded[-1]^1])):
            self.file.write_bytes(data)
            with self.assertRaises(ValueError), self.restore():
                self.fail()
        self.file.unlink()
        self.file.symlink_to(self.state)
        with self.assertRaises(OSError), self.restore():
            self.fail()

    def test_no_publication_of_failed_save(self):
        with patch.object(os, "fsync", side_effect=OSError("injected disk fault")):
            with self.assertRaises(OSError):
                self.save()
        self.assertEqual(list(self.store.iterdir()), [])
        self.state.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(list(self.store.iterdir()), [])
        self.store.chmod(0o755)
        with self.assertRaises(PermissionError):
            self.save()
        with self.assertRaises(ValueError):
            self.p.remove(self.store, "../state")
        self.assertTrue(self.state.exists())

    def test_invalid_descriptor(self):
        from .checkpoint import validate
        self.save()
        with self.restore() as ref:
            for fields in (dict(pid=True), dict(fds=[1, 2]), dict(fds=[99, 99]),
                           dict(root=str(self.root)), dict(version=True)):
                with self.assertRaises(ValueError):
                    validate(dict(ref, **fields))


@unittest.skipUnless(sys.platform == "linux" and os.environ.get("VANDER_CELL_ASSETS"),
                     "explicit trusted KVM fixture")
class Restart(unittest.TestCase):
    def test_two_controllers(self):
        # The first interpreter and its entire VM tree exit before the second starts.
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            key = os.urandom(32)
            for phase in ("save", "restore"):
                result = subprocess.run([sys.executable, "-B", "-m", "lab.test_portable", phase, directory],
                                        input=key, capture_output=True, timeout=55)
                self.assertEqual(result.returncode, 0, result.stderr.decode())


def _controller(phase, directory):
    from contextlib import closing
    from control.microvm import Channel, BOOT
    from . import guardian, portable
    from .cell import Template
    directory = Path(directory)
    sid = "d"*32
    key = sys.stdin.buffer.read(32)
    expected = dict(sum=15, min=-5, max=20, count=2, sequence=1)
    with closing(Template(Path(os.environ["VANDER_CELL_ASSETS"]).resolve())) as template:
        with closing(Channel(template)) as channel:
            identity = directory, os.urandom(32), os.urandom(16).hex(), BOOT.read_text().strip(), channel.bind()
            channel.claim(*identity)
            if phase == "save":
                channel.call("boot")
                result = channel.call("run", [20, -5])["result"]
                ref = channel.call("pause")["checkpoint"]
                portable.save(directory, sid, key, ref, template.initrd_sha256, binding="trusted")
            else:
                with portable.restore(directory, sid, key, template.initrd_sha256, binding="trusted") as ref:
                    channel.call("boot", ref)
                result = channel.call("run")["result"]
                portable.remove(directory, sid)
            unittest.TestCase().assertEqual(result, expected)
            channel.call("stop")
            unittest.TestCase().assertTrue(guardian.verify(*identity))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("save", "restore"):
        _controller(*sys.argv[1:])
    else:
        unittest.main()
