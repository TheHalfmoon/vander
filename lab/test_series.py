"""No real launches. Verify the exact invocation, report contract and failure handling."""
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from .series import main, series, PROFILE, METRICS


def result(n, **changes):
    fixture = dict(profile=PROFILE, production=False, cold=dict(reaped=True,stop_us=n+9), restored=dict(reaped=True,stop_us=n+10),
                   wait_cpu_us=n+6, invoice=dict(status="settled",held_u=0,spent_u=n+7),allocated_bytes=n+8,
                   files_removed=True, ready_us=n, snapshot_us=n+1, restored_tick_us=n+2,
                   restore_with_verification_us=n+3, nonce="PRIVATE", host="/private/path",
                   final=dict(memory_peak_bytes=n+4, cpu_stat=dict(usage_usec=n+5), pids_current=0))
    fixture.update(changes)
    data = b"PRIVATE\n" + json.dumps(fixture).encode() + b"\n"
    return subprocess.CompletedProcess(["mock"], 0, data)


@patch("lab.series.subprocess.run")
class SeriesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.assets = Path(temp.name)
        self.out = self.assets / "series.json"
        self.args = [str(self.assets), str(self.out)]

    def test_default(self, run):
        run.side_effect = [result(n) for n in (5, 2, 3, 1, 4)]
        self.assertEqual(main(self.args), 0)
        self.assertEqual(run.call_count, 5)
        for call in run.call_args_list:
            self.assertEqual(call.args[0], ["systemd-run", "--user", "--scope", "-p", "Delegate=yes", "-p",
                                            "RuntimeMaxSec=60s", "-p", "TimeoutStopSec=2s", "--", "python3", "-B", "-m", "lab.smoke",
                                            str(self.assets.resolve())])
            self.assertFalse(call.kwargs.get("shell"))
            self.assertTrue(call.kwargs["check"])
        text = self.out.read_text()
        self.assertNotIn("PRIVATE", text)
        self.assertNotIn("/private", text)
        report = json.loads(text)
        self.assertEqual(report["failures"], 0)
        self.assertEqual(report["succeeded"], 5)
        for offset, key in enumerate(METRICS):
            self.assertEqual(report["summary"][key], dict(p50=3+offset, p95=5+offset, p99=5+offset))
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main(self.args)
        self.assertEqual(run.call_count, 5)
        self.assertEqual(text, self.out.read_text())

    def test_vsock_is_separate(self, run):
        from .series import VSOCK
        run.return_value=result(4)
        self.assertEqual(series(self.assets,1,True)['failures'],1)
        run.return_value=result(4,profile=VSOCK,cold_ping_us=10,resume_ping_us=11,restore_ping_us=12)
        self.assertEqual(series(self.assets,1,True)['summary']['restore_ping_us']['p50'],12)
        self.assertEqual(run.call_args.args[0][-1],"--vsock")

    def test_bounds(self, run):
        for n in (0, 21, True):
            with self.assertRaises(ValueError):
                series(self.assets, n)
        run.assert_not_called()
        run.side_effect = [result(n) for n in range(20, 0, -1)]
        summary = series(self.assets, 20)["summary"]
        self.assertEqual(summary["ready_us"], dict(p50=10, p95=19, p99=20))

    def test_rejection(self, run):
        for invalid in (dict(production=True), dict(profile="unknown"), dict(files_removed=1),
                        dict(cold=dict(reaped=False)), dict(restored=dict(reaped=False)),
                        dict(final=dict(pids_current=1)), dict(snapshot_us=-1),
                        dict(ready_us=True), dict(ready_us=float("nan"))):
            run.side_effect = [result(4), result(6, **invalid), result(7)]
            report = series(self.assets, 3)
            self.assertEqual((report["succeeded"], report["failures"], report["attempted"]), (1, 1, 2))
            self.assertEqual(report["summary"]["ready_us"]["p95"], 4)
            self.assertEqual(report["failure_code"], "invalid_report")

    def test_failure(self, run):
        for exc in (subprocess.TimeoutExpired("PRIVATE", 70), subprocess.CalledProcessError(1, "PRIVATE")):
            run.side_effect = exc
            errors = StringIO()
            with redirect_stderr(errors):
                self.assertEqual(main(self.args), 1)
            report = json.loads(self.out.read_text())
            self.assertEqual(report["attempted"], 1)
            self.assertEqual(report["summary"], {})
            self.assertNotIn("PRIVATE", self.out.read_text() + errors.getvalue())
            self.out.unlink()
