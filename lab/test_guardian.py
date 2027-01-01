"""Linux-only guardian gates, independent of the opt-in KVM journey."""
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "linux", "Linux guardian")
class Guardian(unittest.TestCase):
    def setUp(self):
        from . import guardian
        self.g = guardian
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.epoch = secrets.token_hex(16)
        self.key = secrets.token_bytes(32)
        self.boot = guardian.BOOT.read_text().strip()
        uid = os.getuid()
        self.group = f"/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/run-p123-i1.scope"
        self.identity = self.directory, self.key, self.epoch, self.boot, self.group

    def test_bind_once_and_reject_stale_supervisor(self):
        frame = self.g.binding(*self.identity)
        def read(path):
            if path == self.g.BOOT:
                return self.boot
            self.assertEqual(path, Path("/proc/123/cgroup"))
            return "0::" + self.group + "/supervisor\n"
        with patch.object(Path, "read_text", read):
            for bad, pid in ((frame, 124), (frame.replace(self.boot.encode(), b"old"), 123),
                             (frame.replace(b"-i1.", b"-i2."), 123)):
                with self.assertRaises(PermissionError):
                    self.g._claim(bad, pid)
            self.assertEqual(self.g._claim(frame, 123), self.identity)
            with self.assertRaises(FileExistsError):
                self.g._claim(frame, 123)
            self.assertFalse(self.g.verify(*self.identity))

    def test_scope_disappearance(self):
        import errno
        from unittest.mock import Mock
        child = Mock()
        with patch.object(self.g, "CG", self.directory), patch.object(os, "waitpid", side_effect=ChildProcessError):
            for code in (errno.ENODEV, errno.ENXIO, errno.ESRCH):
                with patch.object(Path, "read_text", side_effect=OSError(code, "draining")):
                    self.g._drain(child, self.group)
            scope = self.directory / self.group.lstrip("/")
            scope.mkdir(parents=True)
            with patch.object(Path, "read_text", side_effect=[OSError(errno.ENODEV, "busy"),
                                                              "populated 0"]) as read:
                self.g._drain(child, self.group)
                self.assertEqual(read.call_count, 2)
            with patch.object(Path, "read_text", side_effect=PermissionError), self.assertRaises(PermissionError):
                self.g._drain(child, self.group)

    def test_authenticated_receipt(self):
        self.g._publish(*self.identity)
        self.assertTrue(self.g.verify(*self.identity))
        with self.assertRaises(FileExistsError):
            self.g._publish(*self.identity)
        for index, value in ((1, secrets.token_bytes(32)), (2, secrets.token_hex(16)),
                             (3, "another-boot"), (4, self.group + "/other")):
            changed = list(self.identity)
            changed[index] = value
            self.assertFalse(self.g.verify(*changed))
        receipt = self.directory / (self.epoch + ".fenced")
        target = receipt.rename(self.directory / "target")
        receipt.symlink_to(target)
        self.assertFalse(self.g.verify(*self.identity))
        receipt.unlink()
        receipt.write_bytes(b"0" * 64 + b"\n")
        receipt.chmod(0o600)
        self.assertFalse(self.g.verify(*self.identity))

    def test_private_directory(self):
        self.directory.chmod(0o755)
        with self.assertRaises(PermissionError):
            self.g._publish(*self.identity)
        with self.assertRaises(ValueError):
            self.g.binding(self.directory, self.key, "../bad", self.boot, self.group)

    def test_controller_eof_drops_partial_frame_and_drains(self):
        source, owner = os.pipe()
        with os.fdopen(source, "rb") as stream, os.fdopen(owner, "wb", buffering=0) as writer:
            with subprocess.Popen([sys.executable, "-B", "-c", "import sys; sys.stdin.read()"],
                                  stdin=subprocess.PIPE) as child:
                frames = self.g._frames(child, stream.fileno(), lambda: False)
                writer.write(b"hello\npartial")
                self.assertEqual(next(frames), b"hello\n")
                writer.close()
                self.assertEqual(list(frames), [])
                self.g._drain(child, None)
                self.assertEqual(child.returncode, 0)

    def test_no_confirmation_while_scope_populated(self):
        with patch.object(self.g, "CG", self.directory), patch.object(
                self.g.time, "monotonic", side_effect=[0, 3]):
            scope = self.directory / self.group.lstrip("/")
            (scope / "firecracker").mkdir(parents=True)
            (scope / "cgroup.events").write_text("populated 1\n")
            with patch.object(self.g.subprocess, "Popen") as child, self.assertRaises(TimeoutError):
                self.g._drain(child, self.group)
            self.assertEqual((scope / "firecracker/cgroup.kill").read_text(), "1\n")
            self.assertFalse(self.g.verify(*self.identity))

    @unittest.skipUnless(os.getenv("VANDER_CELL_ASSETS"), "explicit KVM fixture")
    def test_sidecar_sigkill_reaps_firecracker(self):
        from control.microvm import gone, local_group
        from .cell import Template
        assets = Path(os.environ["VANDER_CELL_ASSETS"]).resolve(strict=True)
        with closing(Template(assets)) as template, subprocess.Popen([
                "/usr/bin/python3", "-B", "-m", "lab.guardian", "--sealed",
                template.initrd_sha256, *map(str, template.fds)], pass_fds=template.fds,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as guardian:
            def receive():
                self.assertTrue(select.select([guardian.stdout], [], [], 20)[0])
                return json.loads(guardian.stdout.readline(8193))

            pid = receive()["pid"]
            with os.fdopen(os.pidfd_open(pid), "rb", buffering=0) as sidecar:
                deadline = time.monotonic() + 5
                group = local_group(pid)
                while not group and time.monotonic() < deadline:
                    time.sleep(.01)
                    group = local_group(pid)
                self.assertTrue(group)
                identity = self.directory, self.key, self.epoch, self.boot, group
                guardian.stdin.write(self.g.binding(*identity))
                self.assertEqual(receive(), {"bound": True})
                guardian.stdin.write(b'{"action":"boot"}\n')
                self.assertGreater(receive()["pids"], 0)
                members = self.g.CG / group.lstrip("/") / "firecracker/cgroup.procs"
                vmm = int(members.read_text().strip())
                self.assertFalse(self.g.verify(*identity))
                # Leave the controller pipe open. The guardian must discover the
                # dead sidecar itself, kill its orphan and reap the adopted VMM.
                signal.pidfd_send_signal(sidecar.fileno(), signal.SIGKILL)
                self.assertNotEqual(guardian.wait(timeout=8), 0)
                self.assertTrue(gone(self.boot, group))
                self.assertFalse(Path(f"/proc/{vmm}").exists())
                self.assertTrue(self.g.verify(*identity))
