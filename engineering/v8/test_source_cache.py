import hashlib
import io
from pathlib import Path
import tempfile
import unittest

from .source_cache import obtain


class Object(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.path=self.home/"item"
        self.pin=hashlib.sha256(b"right").hexdigest()

    def test_invalid(self):
        for body in (b"wrong",b"oversized"):
            with self.assertRaises(ValueError):
                obtain(self.path,self.pin,5,lambda:io.BytesIO(body))
            self.assertEqual(list(self.home.iterdir()),[])

    def test_conflict(self):
        self.path.write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            obtain(self.path,self.pin,5,lambda:self.fail("download"))
        self.assertEqual(self.path.read_bytes(),b"wrong")

    def test_link(self):
        other=self.home/"other"
        other.write_bytes(b"right")
        self.path.symlink_to(other)
        with self.assertRaises(ValueError):
            obtain(self.path,self.pin,5)

    def test_publish_race(self):
        def reader():
            self.path.write_bytes(b"peer")
            return io.BytesIO(b"right")
        with self.assertRaises(FileExistsError):
            obtain(self.path,self.pin,5,reader)
        self.assertEqual(self.path.read_bytes(),b"peer")

    def test_reuse(self):
        obtain(self.path,self.pin,5,lambda:io.BytesIO(b"right"))
        obtain(self.path,self.pin,5,lambda:self.fail("download"))
        self.assertEqual(self.path.read_bytes(),b"right")
