import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from builds.catalog import Catalog, manifest, PINS
from builds.catalog_release import PUBLIC, SIGNATURE


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "templates.db"

    def open_store(self):
        store = Catalog(self.path, PUBLIC, manifest(), SIGNATURE)
        self.addCleanup(store.close)
        return store

    def test_authentication(self):
        with self.assertRaises(InvalidSignature):
            Catalog(self.path, PUBLIC, manifest() + b" ", SIGNATURE)
        key = Ed25519PrivateKey.generate()
        with self.assertRaises(InvalidSignature):
            Catalog(self.path, PUBLIC, manifest(), key.sign(manifest()))
        with self.assertRaises(PermissionError):
            Catalog(self.path, key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw), b"{}", key.sign(b"{}"))
        self.assertFalse(self.path.exists())

    def test_unauthorized(self):
        store = self.open_store()
        for args in [("ruby", 1, "score.py"), ("python3", True, "score.py"),
                     ("node", 3, "score.js"), ("node", 1, "../score.js"),
                     ("python3", 2, "score.js")]:
            with self.assertRaises(PermissionError):
                store.install(*args)
        with self.assertRaises(PermissionError):
            store.upgrade("node", 2, "score.js")
        with patch.dict(PINS["node"], {"/usr/bin/node": "0" * 64}):
            with self.assertRaises(PermissionError):
                store.install("node", 1, "score.js")

    @unittest.skipUnless(os.environ.get("VANDER_CATALOG_TEST") == "1", "requires pinned Linux guest profile")
    def test_offline_guests(self):
        for runtime, name in [("python3", "score.py"), ("node", "score.js")]:
            with self.subTest(runtime=runtime):
                store = self.open_store()
                self.assertEqual(store.install(runtime, 1, name), 21)
                with self.assertRaises(PermissionError):
                    store.install(runtime, 2, name)
                with patch("builds.catalog.open", return_value=io.BytesIO(b"wrong loader")):
                    with self.assertRaises(PermissionError):
                        store.upgrade(runtime, 2, name)
                self.assertEqual(store.run(runtime), 21)
                self.assertEqual(store.upgrade(runtime, 2, name), 42)
                with self.assertRaises(PermissionError):
                    store.upgrade(runtime, 1, name)
                store.close()
                store = self.open_store()
                self.assertEqual(store.run(runtime), 42)
                self.assertEqual(store.rollback(runtime), 21)
                with self.assertRaises(PermissionError):
                    store.rollback(runtime)
                with store.db:
                    store.db.execute("UPDATE templates SET payload=? WHERE runtime=?", (b"changed", runtime))
                with self.assertRaises(PermissionError):
                    store.run(runtime)
