"""Synthetic W17 protocol tests. No guest, actual Go test or external service."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from qualification import run_capture as runner
from runtime.qualification import REQUIRED


def envelope(key, data, kind=b"profile"):
    message = b"vander.w17." + kind + b".v1\0" + runner.body(data)
    return runner.body(dict(data=data, signature=key.sign(message).hex()))


def log(name):
    return f"=== RUN   {name}\n--- PASS: {name} (0.01s)\nPASS\n"


class Capture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="capture fixture ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.key = Ed25519PrivateKey.generate()
        self.reviewer = Ed25519PrivateKey.generate()
        self.host = dict(boot="boot", kernel="6.8", sku="7950X3D",
                         provider_permission="synthetic", image_sha256="b"*64)
        self.report = dict(self.host, checks=dict.fromkeys(REQUIRED, True),
                           microcode="1", kvm_api=12)
        self.policy = dict(host=self.host, commit="a"*40, concurrency=5, reserve=4,
                           synthetic_only=True, isolation_approved=True, smt=False,
                           valid_until=int(time.time())+3600,
                           observer_key=self.key.public_key().public_bytes_raw().hex(),
                           **dict.fromkeys(("runtime", "template", "seed", "fixtures",
                                            "deny", "preview"), "c"*64))

    def test_approval(self):
        path = self.base / "eligibility.json"

        def check(policy, pin):
            path.write_bytes(envelope(self.reviewer, policy))
            with patch.dict(os.environ, VANDER_ELIGIBILITY=str(path),
                            VANDER_REVIEWER_KEY=self.reviewer.public_key().public_bytes_raw().hex(),
                            VANDER_DEPLOYMENT_SHA256=pin):
                return runner.approved(self.report, "a"*40)

        pin = runner.digest(runner.body(self.policy))
        self.assertEqual(check(self.policy, pin), self.policy)
        with self.assertRaises(ValueError):
            check(dict(self.policy, concurrency=1), pin)
        for override in (dict(concurrency=13), dict(smt=True), dict(valid_until=0),
                         dict(commit="d"*40), dict(host=dict(self.host, boot="other"))):
            policy = dict(self.policy, **override)
            with self.assertRaises(ValueError):
                check(policy, runner.digest(runner.body(policy)))

    def test_hold_ineligible(self):
        with patch.object(runner, "inventory", return_value={}), \
                patch.object(runner, "command") as command:
            self.assertEqual(runner.main(), 2)
            command.assert_not_called()

    def test_named_go_test(self):
        name = "TestHostedRestore"
        for output in ("PASS\n", log(name+"Other"), log(name).replace("--- PASS", "--- SKIP"),
                       log(name)+"--- SKIP: TestHostedRestore/sub\n"):
            with patch.object(runner, "command", return_value=output), self.assertRaises(ValueError):
                runner.go(name, {})

    def test_dirty_source(self):
        with patch.object(runner, "command", return_value="?? stray"), self.assertRaises(ValueError):
            runner.source({})

    def test_external_fresh_only(self):
        with self.assertRaises(ValueError):
            runner.capture(self.policy, runner.ROOT, {})

        def prefill(*args):
            (next(self.base.iterdir()) / "cohort.jsonl").touch()

        with patch.object(runner, "source", return_value=self.policy["commit"]), \
                patch.object(runner, "go", side_effect=prefill) as go, \
                self.assertRaises(ValueError):
            runner.capture(self.policy, self.base, {})
        self.assertEqual(go.call_count, 1)

    def test_link_refused(self):
        target = self.base / "file"
        target.touch()
        link = self.base / "alias"
        os.link(target, link)
        with self.assertRaises(ValueError):
            runner.regular(link)

    def test_missing_sidecar(self):
        def no_proof(name, env, *args):
            if name == "TestCapture":
                Path(args[-1]).touch()

        with patch.object(runner, "source", return_value=self.policy["commit"]), \
                patch.object(runner, "go", side_effect=no_proof), self.assertRaises(FileNotFoundError):
            runner.capture(self.policy, self.base, {})

    def test_bad_trial(self):
        trial = dict(status="ok", nonce=True, safe=True, deleted=True, seed=self.policy["seed"],
                     cohort="run", vm="d"*64, billing="e"*64, send_us=1, echo_us=43, first_us=42,
                     attempts=1, expiry_us=50, stop_us=1_000_050, cpu_us=5, ram_mib_us=10)
        row = dict(ok=True, latency_us=42)
        runner.check_trial(row, trial, self.policy, "run")
        for change in (dict(nonce=False), dict(stop_us=1_000_051), dict(safe=False),
                       dict(deleted=False), dict(attempts=0), dict(billing=""), dict(cpu_us=-1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                runner.check_trial(row, dict(trial, **change), self.policy, "run")

    def test_signed_binding(self):
        raw = runner.body(dict(mode="cold", run=1, trial=1, latency_us=1, ok=True))
        data = self.sidecar(raw, "run", [])
        proof = envelope(self.key, data, b"sidecar")
        with self.assertRaises(InvalidSignature):
            runner.audit(raw, envelope(self.reviewer, data, b"sidecar"), self.policy, "run")
        for payload, run in ((raw+b"\n", "run"), (raw, "replay")):
            with self.assertRaisesRegex(ValueError, "binding"):
                runner.audit(payload, proof, self.policy, run)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            runner.audit(raw, proof, self.policy, "run")

    def sidecar(self, raw, run_id, trials):
        return dict(profile=runner.digest(runner.body(self.policy)), commit=self.policy["commit"],
                    run_id=run_id, sha256=runner.digest(raw), restore=True, revocation=True,
                    deny=True, preview=True, zero_spend_denials=True, cap=True,
                    isolation=True, trials=trials)

    def test_full_synthetic_handoff_to_real_evaluator(self):
        real_command = runner.command
        calls = []

        def fixture(args, env):
            calls.append(args)
            if args[0] != "go":
                return real_command(args, env)
            name = args[5]
            if name == "TestHostedRestore":
                return log(name)
            out = Path(args[-1])
            self.assertTrue(out.is_absolute() and out.parent.parent == self.base)
            self.assertFalse(out.exists())
            rows, trials = [], []
            for mode in ("warm", "cold", "resume"):
                for i in range(1, 6):
                    for j in range(1, 1001):
                        rows.append(runner.body(dict(mode=mode, run=i, trial=j,
                                                     latency_us=42, ok=True)))
                        trials.append(dict(id=[mode, i, j], status="ok", nonce=True,
                                           safe=True, deleted=True, seed=self.policy["seed"],
                                           cohort=env["VANDER_RUN_ID"], vm="d"*64, billing="e"*64,
                                           send_us=1, echo_us=43, first_us=42, attempts=1,
                                           expiry_us=50, stop_us=51, cpu_us=5, ram_mib_us=10))
            raw = b"\n".join(rows)+b"\n"
            out.write_bytes(raw)
            data = self.sidecar(raw, env["VANDER_RUN_ID"], trials)
            out.with_name("sidecar.json").write_bytes(envelope(self.key, data, b"sidecar"))
            return log(name)

        with patch.object(runner, "command", side_effect=fixture), \
                patch.object(runner, "source", return_value=self.policy["commit"]), \
                patch("builtins.print") as output:
            runner.capture(self.policy, self.base, dict(os.environ))
        self.assertEqual([c[5] for c in calls[:2]], ["TestHostedRestore", "TestCapture"])
        self.assertEqual(calls[1][-3:-1], ["-args", "-out"])
        self.assertEqual(calls[2][1:], ["-B", "docs/vander/bench.py", calls[1][-1]])
        self.assertIn("Latency statistics pass only", output.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
