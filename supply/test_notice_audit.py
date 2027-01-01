import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import notice_audit as audit


class NoticeAudit(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for p in [*audit.HERE.glob("notice-*"), audit.HERE / "runtime.spdx.json"]:
            (self.root / p.name).write_bytes(p.read_bytes())

    def test_origin_and_scope(self):
        report = audit.verify(self.root)
        self.assertEqual(report["redistribution"], "HOLD")
        self.assertEqual(report["unresolved"], ["device_tree"])
        self.assertEqual(len(report["packages"]), 7)
        self.assertEqual(sum(bool(p["notices"]) for p in report["packages"].values()), 6)
        self.assertIn("Copyrights in the ANES project", (self.root / audit.EXCERPTS).read_text(encoding="utf8"))

    def test_changed_file_or_register(self):
        for name in (audit.EXCERPTS, "notice-vhost-LICENSE.txt", audit.REGISTER):
            with self.subTest(name=name):
                path = self.root / name
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaises(ValueError):
                    audit.verify(self.root)
                path.write_bytes(original)
        audit.verify(self.root)

    def test_dependency_drift(self):
        doc = self.root / "runtime.spdx.json"
        sbom = json.loads(doc.read_bytes())
        row = next(p for p in sbom["packages"] if p["name"] == "anes")
        for key in ("licenseDeclared", "versionInfo", "comment"):
            with self.subTest(key=key):
                old = row[key]
                row[key] = "changed"
                doc.write_bytes(json.dumps(sbom).encode())
                with self.assertRaises(ValueError):
                    audit.verify(self.root)
                row[key] = old

    def test_reject_unknown_archive_before_unpack(self):
        (self.root / "anes-0.1.6.crate").write_bytes(b"invalid")
        with patch.object(audit.tarfile, "open") as unpack:
            with self.assertRaisesRegex(ValueError, "anes"):
                audit.verify(self.root, cache=self.root)
            unpack.assert_not_called()

    def test_redirect_or_mismatch(self):
        with patch.object(audit, "urlopen") as fetch:
            response = fetch.return_value.__enter__.return_value
            for redirect in (True, False):
                response.url = "https://invalid.example" if redirect else next(iter(audit.verify()["upstream"]))
                response.read.return_value = b"bad"
                with self.assertRaises(ValueError):
                    audit.verify(self.root, upstream=True)


if __name__ == "__main__":
    unittest.main()
