import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from builds.volume import FixtureVolumes, _files, _image, _guest


class VolumeTests(unittest.TestCase):
    def test_rejects_unknown(self):
        for version in (False, 3, "1"):
            with self.assertRaises(PermissionError):
                _files(version)
        with patch("builds.volume.SIGNATURE", bytes(64)):
            from cryptography.exceptions import InvalidSignature
            with self.assertRaises(InvalidSignature):
                _image(1)

    @unittest.skipUnless(os.getenv("VANDER_VOLUME_TEST") == "1", "requires pinned Linux")
    def test_bound(self):
        with tempfile.TemporaryDirectory() as temp:
            from builds.catalog import _stage
            root = Path(temp) / "root"
            out = Path(temp) / "out"
            out.mkdir()
            _stage(root, "python3")
            _guest(root, out, "/out", [
                "s=open('/proc/self/limits').read().splitlines(); "
                "assert any('Max cpu time' in x and x.split()[3:5]==['3','3'] for x in s); "
                "assert any('Max address space' in x and '134217728' in x for x in s); "
                "assert len(open('/proc/net/dev').read().splitlines())<=3"
            ])
            _guest(root, out, "/out", [
                "try:\n    with open('/out/large','wb') as f: f.write(bytes(16777217))\n"
                "except OSError as e: assert e.errno == 27\n"
                "else: raise AssertionError('file limit missing')"
            ])
            self.assertEqual((out / "large").stat().st_size, 16777216)

    @unittest.skipUnless(os.getenv("VANDER_VOLUME_TEST") == "1", "requires pinned Linux")
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "vol.db"
            store = FixtureVolumes(path)
            self.addCleanup(store.close)
            first = store.provision("alpha", "x")
            for action in ("run", "delete", "rollback", "upgrade"):
                with self.assertRaises(PermissionError):
                    store.change("beta", "x", action)
            epoch = store.attach("alpha", "x", "busy")
            with self.assertRaises(PermissionError):
                store.change("alpha", "x", "run")
            store.detach("alpha", "x", "busy", epoch, fenced=True)
            import subprocess
            import sys
            lost = subprocess.run([sys.executable, "-B", "-c", """
import sys, os
from builds.volume import FixtureVolumes
store=FixtureVolumes(sys.argv[1])
store.change("alpha", "x", "run", operation="a"*32)
os._exit(43)
""", str(path)], timeout=20)
            self.assertEqual(lost.returncode, 43)
            self.assertEqual(store.change("alpha", "x", "run", operation="a"*32), (21, first))
            with self.assertRaises(ValueError):
                store.change("alpha", "x", "upgrade", operation="a"*32)
            with patch("builds.volume._execute", side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    store.change("alpha", "x", "upgrade")
            store.close()
            store = FixtureVolumes(path)
            self.addCleanup(store.close)
            failed = subprocess.run([sys.executable, "-B", "-c", """
import sys, os
from unittest.mock import patch
from builds.volume import FixtureVolumes
store = FixtureVolumes(sys.argv[1])
with patch("builds.volume._execute", side_effect=lambda *args: os._exit(42)):
    store.change("alpha", "x", "upgrade")
""", str(path)], timeout=20)
            self.assertEqual(failed.returncode, 42)
            self.assertEqual(store.db.execute("SELECT writer FROM volumes").fetchone(), (None,))
            total, second = store.change("alpha", "x", "upgrade")
            self.assertEqual(total, 21)
            self.assertNotEqual(first["image"], second["image"])
            self.assertEqual(store.change("alpha", "x", "run"), (63, second))
            self.assertEqual(store.change("alpha", "x", "rollback"), (63, first))
            with self.assertRaises(PermissionError):
                store.change("alpha", "x", "rollback")
            self.assertEqual(store.change("alpha", "x", "run"), (84, first))
            with patch.dict("builds.volume._APPROVED", {1: "untrusted"}):
                with self.assertRaisesRegex(PermissionError, "unapproved manifest"):
                    store.change("alpha", "x", "run")
            with store.db:
                store.db.execute("UPDATE images SET receipt=x'00'")
            with self.assertRaisesRegex(PermissionError, "provenance drift"):
                store.change("alpha", "x", "run")
            with store.db:
                store.db.execute("UPDATE images SET layer=x'00'")
            with self.assertRaisesRegex(PermissionError, "image drift"):
                store.change("alpha", "x", "run")
            with store.db:
                store.db.execute("UPDATE snapshots SET total=12")
            with self.assertRaisesRegex(PermissionError, "volume drift"):
                store.change("alpha", "x", "run")
            store.change("alpha", "x", "delete")
            for table in ("volumes", "snapshots", "images", "changes"):
                self.assertFalse(store.db.execute(f"SELECT * FROM {table}").fetchone())
