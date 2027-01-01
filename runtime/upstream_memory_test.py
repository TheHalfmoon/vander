"""Modified E2B Runtime memory_compatibility_test.go vectors, Apache-2.0.
Copyright 2023 FoundryLabs, Inc. See upstream_LICENSE and engineering/v4/source-reuse.md.
"""
import sys
import unittest
from unittest.mock import patch

from .upstream_memory import Metrics, admission, can_place

MIB = 1 << 20


class Admission(unittest.TestCase):
    def test_forks(self):
        from .upstream_memory import fork_fits
        for count, capacity in [(None, 2), (100, 101)]:
            self.assertTrue(fork_fits(count, capacity))
        for count, capacity in [(None, 0), (1, 1), (2, 2), (101, 500), (0, 2),
                                (-1, 1), (True, 2), (1, 2.0)]:
            self.assertFalse(fork_fits(count, capacity))

    def node(self, used, pages_used=0):
        return Metrics(4096*MIB, used*MIB, 2*MIB, 1000, pages_used, 0)

    def test_ordinary(self):
        self.assertTrue(admission(self.node(3300), 512, limit=95))
        self.assertFalse(admission(self.node(3500), 512, limit=95))
        self.assertTrue(admission(Metrics(8192*MIB, 7100*MIB, 2*MIB, 3500, 0, 0), 512))

    def test_surplus(self):
        full = self.node(3000, 1000)
        self.assertTrue(admission(full, 512, limit=95))
        self.assertFalse(admission(full, 512, huge=[512], limit=95))
        self.assertFalse(admission(self.node(3000, 1256), 512, limit=95))

    def test_inflight(self):
        self.assertTrue(admission(self.node(3000), 512, huge=[1024], limit=95))
        self.assertFalse(admission(self.node(3000), 512, huge=[1024], ordinary=[512], limit=95))

    def test_exact_fit(self):
        for allocated, ok in ((3584, True), (3600, False)):
            node = Metrics(4096*MIB, 0, 2*MIB, 0, 0, 0, allocated*MIB)
            self.assertEqual(admission(node, 512), ok)

    def test_host(self):
        info = ("MemTotal: 2048000 kB\nMemAvailable: 1228800 kB\nHugepagesize: 2048 kB\n"
                "HugePages_Total: 0\nHugePages_Free: 0\nHugePages_Rsvd: 0\nHugetlb: 0 kB\n")
        with patch("pathlib.Path.read_text", return_value=info):
            self.assertTrue(can_place(1000))
            self.assertFalse(can_place(1001))
        for bad in ("", info + info, info.replace("Hugetlb: 0", "Hugetlb: 2048")):
            with patch("pathlib.Path.read_text", return_value=bad):
                self.assertFalse(can_place(1024))

    @unittest.skipUnless(sys.platform == "linux", "Linux Firecracker")
    def test_denial_before_vmm(self):
        from lab.cell import Cell
        with patch("lab.cell.can_place", return_value=False) as gate, patch("lab.smoke.instance") as start:
            for restore in (False, True):
                with self.assertRaisesRegex(RuntimeError, "headroom"):
                    Cell.launch(None, restore)
            self.assertEqual(gate.call_count, 2)
            start.assert_not_called()
