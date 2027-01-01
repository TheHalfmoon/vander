"""Offline validation of development staging. No downloads or process launches."""
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from supply import dev_assets as assets


class Stage(unittest.TestCase):
    def test_index(self):
        data = f"Package: {assets.PACKAGE}\nSource: linux-signed\nVersion: {assets.VERSION}\nArchitecture: amd64\nSHA256: {assets.PIN}\n".encode()
        release = f" {sha256(data).hexdigest()} {len(data)} main/binary-amd64/Packages\n".encode()
        for index in (data, data[:-1], data.replace(b"amd64", b"other")):
            with patch.object(Path, "read_bytes", side_effect=[b"signed", index]), \
                    patch.object(subprocess, "check_output", return_value=release):
                if index == data:
                    self.assertEqual(assets.metadata()["SHA256"], assets.PIN)
                else:
                    with self.assertRaises(ValueError):
                        assets.metadata()

    def test_signature_failure(self):
        with patch.object(Path, "read_bytes", return_value=b"invalid"), \
                patch.object(subprocess, "check_output", side_effect=subprocess.CalledProcessError(1, "gpgv")):
            with self.assertRaises(subprocess.CalledProcessError):
                assets.metadata()

    def test_payload(self):
        elf = b"\x7fELF\x02\x01" + bytes(12) + b"\x3e\0"
        image = bytearray(5 * 512)
        image[0x202:0x206] = b"HdrS"
        struct.pack_into("<II", image, 0x248, 0, 8)
        image += b"\x28\xb5\x2f\xfd" + struct.pack("<I", len(elf))
        with patch.object(subprocess, "check_output", return_value=elf):
            with self.assertRaises(ValueError):
                assets.extract(image)
            with patch.object(assets, "ELF_PIN", sha256(elf).hexdigest()):
                self.assertEqual(assets.extract(image), elf)
                with self.assertRaises(ValueError):
                    assets.extract(image[:-1])
                image[0x202] = 0
                with self.assertRaises(ValueError):
                    assets.extract(image)

    def test_no_replace(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(FileExistsError):
                assets.stage(Path(folder))
