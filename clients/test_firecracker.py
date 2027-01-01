"""Offline input guards only. The separate acceptance script requires real KVM."""
import os
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from firecracker import summary, validate
from firecracker_accept import verify_meter
from mcp_stdio import enabled_tools, invoke


class GuestGuards(unittest.TestCase):
    def test_recorded_vm_receipts(self):
        rows = [json.loads(row) for row in
                (Path(__file__).parent/"testdata/firecracker.jsonl").read_text().splitlines()]
        self.assertEqual([r["client"] for r in rows], ["python","typescript","cli","mcp"])
        for row in rows:
            verify_meter(row)
            self.assertEqual(row["first"],row["restored"])
            self.assertEqual(row["second"]["sequence"],2)
            row["usage"]["spent_u"] += 1
            with self.assertRaisesRegex(ValueError,"receipt mismatch"):
                verify_meter(row)

    def test_non_guest_backends_are_denied_before_write(self):
        for mode in ("simulation", "linux-dev", "linux-fixture"):
            client = Mock()
            client.system.return_value = {"mode": mode}
            with self.assertRaisesRegex(RuntimeError, "firecracker-dev"):
                summary(client,"box",[0])
            client.write.assert_not_called()
            client.start.assert_not_called()

    def test_allowlist(self):
        validate([-1000000,0,1000000])
        validate([0]*256)
        for values in ([], [1]*257, [1.0], [None], [True], [1000001], [-1000001], "pwd", {}):
            with self.assertRaises(ValueError):
                validate(values)

    def test_mcp_requires_opt_in(self):
        client = Mock()
        with patch.dict(os.environ,VANDER_ENABLE_SUMMARY="0"):
            self.assertNotIn("summary",enabled_tools())
            with self.assertRaises(ValueError):
                invoke(client,"b","summary",dict(values=[1]))
        with patch.dict(os.environ,VANDER_ENABLE_SUMMARY="1"):
            self.assertIn("summary",enabled_tools())
            for name,args in (("summary",dict(path="custom",values=[1])),
                              ("summary",dict(values=None)), ("summary",dict(values=[True])),
                              ("resume",dict(box="other")), ("last_result",dict(argv=[]))):
                with self.assertRaises(ValueError):
                    invoke(client,"b",name,args)
        self.assertFalse(client.mock_calls)
