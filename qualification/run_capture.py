"""W17 physical lab capture only. See engineering/v7/capture.md."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from control.evidence import body
from runtime.qualification import Profile, blockers, inventory


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sha(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def decode(raw):
    return json.loads(raw.decode("utf8"), object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, "nonfinite JSON"))


def regular(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "unsafe evidence file")
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)), "rb") as f:
        require(os.path.samestat(info, os.fstat(f.fileno())), "replaced file")
        return f.read()


def signed(raw, key, kind):
    envelope = decode(raw)
    require(set(envelope) == {"data", "signature"} and sha(key), "signature envelope")
    message = b"vander.w17." + kind + b".v1\0" + body(envelope["data"])
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
        bytes.fromhex(envelope["signature"]), message)
    return envelope["data"]


def approved(report, commit):
    reviewer = os.environ["VANDER_REVIEWER_KEY"]
    eligibility = Path(os.environ["VANDER_ELIGIBILITY"])
    require(eligibility.is_absolute() and not eligibility.resolve().is_relative_to(ROOT),
            "external eligibility required")
    policy = signed(regular(eligibility), reviewer, b"profile")
    require(digest(body(policy)) == os.environ["VANDER_DEPLOYMENT_SHA256"],
            "foreign deployment")
    p = Profile(**policy["host"])
    missing = blockers(report, p, lambda host: host == policy["host"])
    require(not missing and "7950X3D" in p.sku, "host mismatch " + ",".join(missing))
    require(policy["commit"] == commit and type(policy["valid_until"]) is int
            and policy["valid_until"] > time.time() and policy["smt"] is False
            and type(policy["reserve"]) is int and policy["reserve"] == 4
            and type(policy["concurrency"]) is int and policy["concurrency"] in (1, 5)
            and policy["synthetic_only"] is True and policy["isolation_approved"] is True
            and policy["observer_key"] != reviewer and all(sha(policy[k]) for k in
                ("observer_key", "runtime", "template", "seed", "deny", "preview", "fixtures")),
            "ineligible profile")
    return policy


def command(args, env):
    result = subprocess.run(args, cwd=ROOT, env=env, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, check=True)
    return result.stdout


def source(env):
    require(not command(["git", "status", "--porcelain", "--untracked-files=all"], env),
            "dirty source")
    commit = command(["git", "rev-parse", "--verify", "HEAD"], env).strip()
    require(re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", commit), "source SHA")
    return commit


def go(name, env, *extra):
    log = command(["go", "test", "./qualification", "-v", "-run", name,
                   "-count=1", *extra], env)
    lines = log.splitlines()
    start = "=== RUN   " + name
    passed = [i for i, line in enumerate(lines)
              if re.fullmatch(r"--- PASS: " + name + r" \([0-9.]+s\)", line)]
    require(lines.count(start) == len(passed) == 1 and lines.index(start) < passed[0]
            and "PASS" in lines[passed[0]+1:]
            and not re.search(r"(?m)^\s*--- (SKIP|FAIL):", log), name + " incomplete")


def audit(raw, proof, policy, run_id):
    data = signed(proof, policy["observer_key"], b"sidecar")
    require(data["profile"] == digest(body(policy)) and data["commit"] == policy["commit"]
            and data["run_id"] == run_id and data["sha256"] == digest(raw), "binding")
    require(all(data[k] is True for k in ("restore", "revocation", "deny", "preview",
                                         "zero_spend_denials", "cap", "isolation")), "safety")
    trials = data["trials"]
    require(isinstance(trials, list) and len(trials) == 15000, "incomplete proof")
    seen = set()
    for line, trial in zip(raw.splitlines(), trials, strict=True):
        row = decode(line)
        uid = [row[k] for k in ("mode", "run", "trial")]
        require(set(row) == {"mode", "run", "trial", "ok", "latency_us"}
                and body(uid) == body(trial["id"]) and body(uid) not in seen, "trial binding")
        seen.add(body(uid))
        check_trial(row, trial, policy, run_id)


def check_trial(row, trial, policy, run_id):
    require(row["ok"] is True and trial["status"] == "ok"
            and all(trial[k] is True for k in ("nonce", "safe", "deleted"))
            and trial["seed"] == policy["seed"] and trial["cohort"] == run_id
            and sha(trial["vm"]) and sha(trial["billing"]), "incorrect or unsafe trial")
    require(all(type(trial[k]) is int and trial[k] >= 0 for k in
                ("send_us", "echo_us", "stop_us", "expiry_us", "cpu_us", "ram_mib_us",
                 "attempts", "first_us")) and trial["attempts"] >= 1
            and trial["first_us"] <= row["latency_us"] < 30_000_000
            and trial["echo_us"] - trial["send_us"] == row["latency_us"]
            and trial["echo_us"] <= min(trial["expiry_us"], trial["stop_us"])
            and trial["stop_us"] <= trial["expiry_us"] + 1_000_000,
            "attempt, timing or stop failure")


def capture(policy, parent, env):
    base = parent.resolve(strict=True)
    require(not base.is_relative_to(ROOT), "external directory required")
    directory = Path(tempfile.mkdtemp(dir=base, prefix="w17-"))
    print("Private capture directory", directory, flush=True)
    info = directory.lstat()
    if sys.platform == "linux":
        require(stat.S_IMODE(info.st_mode) == 0o700 and info.st_uid == os.getuid(),
                "private directory required")
    out = directory / "cohort.jsonl"
    proof = directory / "sidecar.json"
    run_id = secrets.token_hex(32)
    env = dict(env, VANDER_RUN_ID=run_id)
    require(not any(directory.iterdir()), "preexisting evidence")
    go("TestHostedRestore", env)
    require(source(env) == policy["commit"] and not any(directory.iterdir())
            and time.time() < policy["valid_until"], "changed before capture")
    go("TestCapture", env, "-args", "-out", str(out))
    require(source(env) == policy["commit"], "changed during capture")
    raw, sidecar = regular(out), regular(proof)
    audit(raw, sidecar, policy, run_id)
    stats = command([sys.executable, "-B", "docs/vander/bench.py", str(out)], env)
    require(os.path.samestat(info, directory.lstat()) and regular(out) == raw
            and regular(proof) == sidecar and source(env) == policy["commit"]
            and time.time() < policy["valid_until"], "changed or expired evidence")
    print(stats, end="")


def main():
    try:
        require(Path.cwd().resolve() == ROOT and __debug__, "normal Python from repo root required")
        report = inventory()
        missing = [k for k in blockers(report) if k != "approved_profile"]
        require(not missing, "host " + ",".join(missing))
        env = dict(os.environ, GOFLAGS="", GOENV="off", GOWORK="off", GOPROXY="off",
                   GOTOOLCHAIN="local", GOSUMDB="off", GIT_OPTIONAL_LOCKS="0")
        for name in ("hosted_restore_test.go", "capture_test.go"):
            require((ROOT / "qualification" / name).is_file(), "missing " + name)
        commit = source(env)
        policy = approved(report, commit)
        env["VANDER_SOURCE_SHA"] = commit
        capture(policy, Path(os.environ["VANDER_EVIDENCE_BASE"]), env)
    except (OSError, ValueError, TypeError, KeyError, InvalidSignature, RecursionError,
            subprocess.SubprocessError) as exc:
        print("HOLD", type(exc).__name__, str(exc), file=sys.stderr)
        return 2
    print("One cohort evaluated. Pilot remains HOLD pending independent gates.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
