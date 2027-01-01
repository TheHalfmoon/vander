"""No KVM required. Linux kernel enforces seals and file description semantics."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "linux", "Linux memfd")
class Cache(unittest.TestCase):
    def test_read_only_and_final_digest(self):
        from . import cell

        def build(argv, **kwargs):
            for name in cell.IMAGES:
                (Path(argv[-1]) / name).write_bytes(name.encode())

        with patch.object(cell.subprocess, "run", build):
            template = cell.Template(Path("/unused"))
        with self.assertRaises(PermissionError):
            os.pwrite(template.fds[0], b"b", 0)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in cell.IMAGES:
                (root / name).write_bytes(name.encode())
            pins = {name+"-v1.19.0-x86_64": cell.smoke.digest(root / name)
                    for name in ("firecracker", "jailer")}
            with patch.object(cell.smoke, "LOCK", {"members": pins}), patch.object(
                    cell.smoke, "ELF_PIN", cell.smoke.digest(root / "kernel")):
                for n in range(3):
                    dest = root / str(n)
                    dest.mkdir()
                    fds = [os.dup(fd) for fd in template.fds]
                    if n == 2:
                        with self.assertRaisesRegex(RuntimeError, "artifact mismatch"):
                            cell.materialize(dest, "0"*64, fds)
                    else:
                        cell.materialize(dest, template.initrd_sha256, fds)
                        for name in cell.IMAGES:
                            self.assertEqual((dest / name).read_bytes(), name.encode())
                            self.assertEqual((dest / name).stat().st_mode & 0o777,
                                             0o500 if name == "firecracker" else 0o400)
        template.close()
        for fd in template.fds:
            with self.assertRaises(OSError):
                os.fstat(fd)

    def test_reject_unsealed(self):
        from . import cell
        fd = os.memfd_create("vander-test", os.MFD_ALLOW_SEALING)
        self.addCleanup(os.close, fd)
        with self.assertRaisesRegex(RuntimeError, "unsealed image"):
            cell.materialize(Path("/unused"), "0"*64, [fd])
