"""Explicit development host only. Check unassigned sidecars and one-shot transfer."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from contextlib import closing


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_CELL_ASSETS"), "local KVM assets")
class PreStage(unittest.TestCase):
    def test_cleanup(self):
        from control.microvm import MicroVM, Problem, gone, BOOT
        from control.store import uid
        with tempfile.TemporaryDirectory() as tmp, closing(MicroVM(
                Path(tmp)/"service", uid(), mode="firecracker-dev",
                assets=os.environ["VANDER_CELL_ASSETS"])) as service:
            service.pre_stage()
            stale, _, timer = service.staged
            group = stale.bind()
            with self.assertRaisesRegex(Problem, "STAGE_BUSY"):
                service.pre_stage()
            timer.join(timeout=8)
            self.assertIsNone(service.staged)
            self.assertEqual(stale.process.poll(), 0)
            self.assertTrue(gone(BOOT.read_text().strip(), group))
            service.pre_stage()
            prepared = service.staged[0].process
            with closing(service.next_channel()) as claimed:
                self.assertIs(claimed.process, prepared)
                self.assertIsNone(service.staged)
                with closing(service.next_channel()) as other:
                    self.assertNotEqual(other.process.pid, prepared.pid)
            self.assertEqual(prepared.returncode, 0)
            service.pre_stage()
            unused = service.staged[0].process
        self.assertEqual(unused.returncode, 0)
