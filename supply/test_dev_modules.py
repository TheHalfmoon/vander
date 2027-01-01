"""Synthetic offline checks. No kernel or privileged calls."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from supply import dev_modules as modules


class GuestModules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.expected = [self.folder / name for name in modules.PINS]
        for path in reversed(self.expected):
            path.write_bytes(path.name.encode())
        self.enterContext(patch.object(modules, "PINS", {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.expected}))

    def test_order(self):
        result = modules.module_files(self.folder)
        self.assertEqual([p.stem for p in result],
                         ["vsock", "vmw_vsock_virtio_transport_common", "vmw_vsock_virtio_transport"])

    def test_corrupted(self):
        self.expected[-1].write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "digest"):
            modules.module_files(self.folder)

    def test_unexpected(self):
        (self.folder / "other.ko").touch()
        with self.assertRaisesRegex(ValueError, "directory"):
            modules.module_files(self.folder)

    def test_missing(self):
        self.expected[0].unlink()
        with self.assertRaisesRegex(ValueError, "directory"):
            modules.module_files(self.folder)

    def test_metadata(self):
        data = (f"Package: {modules.PACKAGE}\nSource: linux\nArchitecture: amd64\nSHA256: {modules.PIN}\n"
                f"Version: {modules.VERSION}\nSize: 169707712\n").encode()
        release = f" {hashlib.sha256(data).hexdigest()} {len(data)} main/binary-amd64/Packages\n".encode()
        with patch.object(subprocess, "check_output", return_value=release):
            with patch.object(Path, "read_bytes", side_effect=[b"signed", data]):
                self.assertEqual(modules.metadata(), 169707712)
            with patch.object(Path, "read_bytes", side_effect=[b"signed", data[:-1]]):
                with self.assertRaises(ValueError):
                    modules.metadata()
