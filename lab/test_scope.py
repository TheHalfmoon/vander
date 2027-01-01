"""Run systemd-run --user --scope -p Delegate=yes -- python3 -B -m unittest -v lab.test_scope."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from .scope import delegated, own_unit, read


class ScopeTests(unittest.TestCase):
    def test_no_invocation(self):
        with patch.dict(os.environ, {"INVOCATION_ID": ""}), self.assertRaises(PermissionError):
            with delegated():
                self.fail("unexpected authority")

    @unittest.skipUnless(sys.platform == "linux" and os.getenv("INVOCATION_ID"), "requires a transient scope")
    def test_sequential_and_cleanup(self):
        unit, _ = own_unit()
        with delegated() as scope:
            with self.assertRaises(PermissionError):
                scope.attach(os.getpid())
            for _ in range(2):
                with subprocess.Popen([sys.executable, "-I", "-B", "-c",
                                       "import sys; input(); data=bytearray(4194304); print(len(data))"],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
                    try:
                        scope.attach(child.pid)
                        with self.assertRaises(PermissionError):
                            scope.attach(child.pid)
                        self.assertEqual(read(scope.vmm / "cgroup.procs"), str(child.pid))
                        self.assertEqual(child.communicate("\n", timeout=5)[0], "4194304\n")
                    finally:
                        if child.poll() is None:
                            child.kill()
                report = scope.measure()
                self.assertEqual(report["limits"], {"cpu.max": "100000 100000", "memory.swap.max": "0",
                                                    "memory.max": "1073741824", "pids.max": "64"})
                self.assertGreaterEqual(report["memory_peak_bytes"], 4194304)
                self.assertEqual(report["memory_events"]["oom_kill"], 0)
                self.assertFalse(report["io"]["enabled"])
                self.assertEqual(report["pids_current"], 0)
            print(json.dumps(report, sort_keys=True))
        with self.assertRaises(PermissionError):
            scope.measure()
        self.assertEqual(read(unit / "cgroup.procs"), str(os.getpid()))
        self.assertEqual(read(unit / "cgroup.subtree_control"), "")
        self.assertFalse(scope.vmm.exists() or scope.supervisor.exists())

    @unittest.skipUnless(sys.platform == "linux" and os.getenv("INVOCATION_ID"), "requires a transient scope")
    def test_interrupted(self):
        child = None
        try:
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                with delegated() as scope:
                    child = subprocess.Popen(["/usr/bin/sleep", "20"])
                    scope.attach(child.pid)
                    raise RuntimeError("interrupted")
            self.assertEqual(child.wait(timeout=3), -9)
            self.assertFalse(scope.vmm.exists() or scope.supervisor.exists())
        finally:
            if child is not None and child.poll() is None:
                child.kill()
                child.wait()
