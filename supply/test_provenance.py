"""Offline rejection fixtures. No VM or guest binary execution."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import provenance


class Provenance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.assets = self.root / "assets"
        (self.assets / "modules").mkdir(parents=True)
        self.pins = {}
        for name in ["firecracker", "jailer", "vmlinux", "modules/vsock.ko"]:
            data = name.encode()
            (self.assets / name).write_bytes(data)
            self.pins["assets/" + name] = sha256(data).hexdigest()

    def test_manifest(self):
        real = provenance._manifest()
        self.assertIn("initrd/workload", real)
        contents = (provenance.ROOT / "supply/runtime.spdx.json").read_bytes()
        edited = json.loads(contents)
        edited["packages"][0]["versionInfo"] = "v0"
        target = self.root / "supply/runtime.spdx.json"
        target.parent.mkdir()
        with patch.object(provenance, "ROOT", self.root):
            for raw in [b"{", b"{}", contents + b" ", json.dumps(edited).encode()]:
                target.write_bytes(raw)
                with self.assertRaisesRegex(ValueError, "manifest"):
                    provenance._manifest()
            target.write_bytes(contents)
            self.assertEqual(provenance._manifest(), real)

    def test_guest_graph(self):
        from .dev_modules import PINS
        from .inventory import TOOLS

        pins = provenance._manifest()
        document = json.loads((provenance.ROOT / "supply/runtime.spdx.json").read_bytes())
        packages = document["packages"]
        ids = {p["SPDXID"] for p in packages}
        self.assertEqual(len(ids), len(packages))
        files = {p["name"]: p["SPDXID"] for p in packages if p["name"] in pins}
        root = document["SPDXID"]
        edges = {(r["spdxElementId"], r["relationshipType"], r["relatedSpdxElement"])
                 for r in document["relationships"]}
        self.assertEqual(len(edges), len(document["relationships"]))
        # Trace both directions because SPDX build inputs point to the product.
        reached = {root}
        while True:
            adjacent = {item for a, _, b in edges if a in reached or b in reached for item in (a, b)}
            if adjacent <= reached:
                break
            reached.update(adjacent)
        self.assertEqual(reached, ids | {root})
        for a, _, b in edges:
            self.assertIn(a, reached)
            self.assertIn(b, reached)
        modules = {files["assets/modules/" + name] for name in PINS}
        for profile in ("plain", "vsock", "workload"):
            guest = files["initrd/" + profile]
            self.assertIn((root, "DESCRIBES", guest), edges)
            self.assertIn((guest, "GENERATED_FROM", files["lab/guest.c"]), edges)
            self.assertIn((files["lab/initrd.py"], "BUILD_TOOL_OF", guest), edges)
            for *_, paths in TOOLS.values():
                for path in paths:
                    kind = "BUILD_DEPENDENCY_OF" if path.endswith((".a", ".o")) else "BUILD_TOOL_OF"
                    self.assertIn((files["builder" + path], kind, guest), edges)
            included = {b for a, kind, b in edges if a == guest and kind == "CONTAINS"}
            self.assertEqual(included, set() if profile == "plain" else modules)

    def test_unknown_assets(self):
        with patch.object(provenance, "_manifest", return_value=self.pins):
            provenance.verify_assets(self.assets)
            for name in ["unlisted", "modules/unlisted"]:
                extra = self.assets / name
                extra.touch()
                with self.assertRaisesRegex(ValueError, "set"):
                    provenance.verify_assets(self.assets)
                extra.unlink()
            (self.assets / "jailer").write_bytes(b"wrong version")
            with self.assertRaisesRegex(ValueError, "artifact"):
                provenance.verify_assets(self.assets)

    def test_symlink(self):
        tool = self.assets / "firecracker"
        target = self.root / "tool"
        tool.rename(target)
        try:
            tool.symlink_to(target)
        except OSError:
            self.skipTest("symlink creation unavailable")
        with patch.object(provenance, "_manifest", return_value=self.pins):
            with self.assertRaisesRegex(ValueError, "artifact"):
                provenance.verify_assets(self.assets)

    def test_profile_confusion(self):
        for key in ["plain", "vsock", "workload"]:
            self.pins["initrd/" + key] = sha256(key.encode()).hexdigest()
        image = self.root / "initrd"
        image.write_bytes(b"workload")
        with patch.object(provenance, "_manifest", return_value=self.pins):
            provenance.verify_initrd(image, workload=True)
            for mode in [False, None, 1]:
                with self.assertRaises(ValueError):
                    provenance.verify_initrd(image, workload=mode)
