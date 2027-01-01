"""Offline negative controls. For the live test set VANDER_LINK_ASSETS and VANDER_LINK_CACHE."""
import os
from pathlib import Path
import tempfile
import unittest
import zlib

from . import link_audit as link


class AuditTests(unittest.TestCase):
    def test_debug_pair(self):
        body = b"companion"
        record = b"jailer.debug\0\0\0\0" + zlib.crc32(body).to_bytes(4, "little")
        headers = ".gnu_debuglink PROGBITS 0000 0001 0014"
        link.debug_pair(b"!" + record, headers, body, "jailer")
        for candidate, meta, data in [(record, "", body), (record, headers, body + b"x"),
                                      (b"X" + record[1:], headers, body), (record[:-1], headers, body)]:
            with self.assertRaises(ValueError):
                link.debug_pair(b"!" + candidate, meta, data, "jailer")

    def test_registry_and_symbol_evidence(self):
        raw = b"/usr/local/rust/registry/src/index.crates.io-abcd/my-lib-1.0.0/src/lib.rs"
        raw += b"\0/cargo/registry/abcd/libc-0.2.189\0"
        symbols = " _RNtCs8abc_6my_lib3def\n _RNtCs4a_3std2io\n"
        locked = {"my-lib-1.0.0": "my-lib", "my-lib-1.1.0": "my-lib", "other-1": "other"}
        result = link.rust_evidence(raw, symbols, locked)
        self.assertEqual(result["versioned_registry_paths"], ["my-lib-1.0.0"])
        self.assertEqual(result["sysroot_registry_paths"], ["libc-0.2.189"])
        self.assertEqual(result["symbol_name_candidates"]["my_lib"], ["my-lib-1.0.0", "my-lib-1.1.0"])
        self.assertEqual(result["symbol_name_candidates"]["std"], [])
        self.assertEqual(result["lock_without_path_or_name_signal"], ["other-1"])
        for body, text in [(raw.replace(b"1.0.0", b"1.0.1"), symbols), (raw, ""),
                           (raw, symbols + " aws_lc_0_47_0_example")]:
            with self.assertRaises(ValueError):
                link.rust_evidence(body, text, locked)

    def test_map_rejects_missing_and_unknown(self):
        # Synthetic paths remain entirely inside a private temporary directory.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            obj, archive = root / "crt1.o", root / "libc.a"
            pins = {"builder" + str(v): "pin" for v in (obj, archive)}
            # Use POSIX paths as emitted by GNU ld, including under Windows.
            path = archive.as_posix()
            report = ("Archive member included to satisfy reference by file (symbol)\n\n"
                      f"{path}(start.o)\n  {obj} (main)\nDiscarded input sections\n"
                      f"LOAD {archive}\nLOAD {obj}\n")
            result = link.map_inputs(report, pins, root)
            self.assertEqual(result["archives"]["builder" + str(archive)], ["start.o"])
            for invalid in [report.replace("(start.o)", ""), report.replace("Discarded", "Skipped"),
                            report + f"LOAD {root / 'evil.o'}\n", report.replace(f"LOAD {obj}", "")]:
                with self.assertRaises(ValueError):
                    link.map_inputs(invalid, pins, root)

    def test_report_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report"
            data = link.canonical({"b": 2, "a": ["file"]})
            self.assertEqual(data, link.canonical({"a": ["file"], "b": 2}))
            path.write_bytes(data)
            digest = link.sha256(data).hexdigest()
            self.assertEqual(link.pinned(path, digest), data)
            for edit in [data[:-1], data + b"x", data.replace(b"file", b"fake")]:
                path.write_bytes(edit)
                with self.assertRaises(ValueError):
                    link.pinned(path, digest)

    @unittest.skipUnless(os.getenv("VANDER_LINK_ASSETS") and os.getenv("VANDER_LINK_CACHE"),
                         "requires pinned Ubuntu builder and release cache")
    def test_live(self):
        assets = Path(os.environ["VANDER_LINK_ASSETS"])
        cache = Path(os.environ["VANDER_LINK_CACHE"])
        report = link.audit(assets, cache)
        self.assertEqual(report["redistribution"], "HOLD")
        self.assertEqual(report["musl"]["publisher_revision"], "NOASSERTION")
        for name, counts in (("firecracker", (198, 25)), ("jailer", (143, 5))):
            binary = report["binaries"][name]
            self.assertEqual((len(binary["musl_dwarf_paths"]), len(binary["versioned_registry_paths"])), counts)
        for name, libc in (("plain", 436), ("vsock", 444), ("workload", 449)):
            guest = report["guests"][name]
            self.assertEqual({Path(k).name: len(v) for k, v in guest["archives"].items()},
                             {"libc.a": libc, "libgcc.a": 4, "libgcc_eh.a": 3})


if __name__ == "__main__":
    unittest.main()
