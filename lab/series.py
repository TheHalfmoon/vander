"""Serial measurements for a trusted development fixture. Absence of measurement is never zero."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

PROFILE = "wsl-trusted-fixture"
METRICS = ("ready_us", "snapshot_us", "restored_tick_us", "restore_with_verification_us",
           "final.memory_peak_bytes", "final.cpu_stat.usage_usec","wait_cpu_us","invoice.spent_u","allocated_bytes","cold.stop_us","restored.stop_us")
ROOT = Path(__file__).resolve().parents[1]


def integer(n):
    return type(n) is int and 0 <= n < 2**63


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate report field")
    return data


VSOCK="wsl-trusted-vsock"
PING=("cold_ping_us","resume_ping_us","restore_ping_us")

def sanitize(stdout,profile=PROFILE):
    if not stdout or len(stdout) > 1 << 20:
        raise ValueError("unexpected output size")
    row = json.loads(stdout.splitlines()[-1], object_pairs_hook=unique)
    if row["profile"] != profile or row["production"] is not False:
        raise ValueError("fixture profile")
    if (row["files_removed"] is not True or row["cold"]["reaped"] is not True
            or row["restored"]["reaped"] is not True or not integer(row["final"]["pids_current"])
            or row["final"]["pids_current"] != 0):
        raise ValueError("incomplete cleanup")
    if row["invoice"]["status"]!="settled" or row["invoice"]["held_u"]!=0 or row["invoice"]["spent_u"]>140:
        raise ValueError("shadow settlement")
    sample = {}
    for metric in METRICS+(PING if profile==VSOCK else ()):
        value = row
        for key in metric.split("."):
            value = value[key]
        if not integer(value):
            raise ValueError("invalid measurement")
        sample[metric] = value
    return sample


def summarize(samples,profile=PROFILE):
    if not samples:
        return {}
    summary = {}
    for metric in METRICS+(PING if profile==VSOCK else ()):
        values = sorted(sample[metric] for sample in samples)
        summary[metric] = {f"p{p}": values[(p * len(values) + 99) // 100 - 1] for p in (50, 95, 99)}
    return summary


def series(assets, count, linked=False):
    if type(count) is not int or not 1 <= count <= 20:
        raise ValueError("count must be between 1 and 20")
    path = assets.resolve(strict=True)
    if not path.is_dir():
        raise ValueError("assets directory required")
    command = ["systemd-run", "--user", "--scope", "-p", "Delegate=yes", "-p", "RuntimeMaxSec=60s", "-p", "TimeoutStopSec=2s",
               "--", "python3", "-B", "-m", "lab.smoke", str(path)]
    profile=VSOCK if linked else PROFILE
    if linked:
        command.append("--vsock")
    samples = []
    failure = None
    for _ in range(count):
        try:
            proc = subprocess.run(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, timeout=70, check=True)
            samples.append(sanitize(proc.stdout,profile))
        except subprocess.TimeoutExpired:
            failure = "timeout"
        except (OSError, subprocess.CalledProcessError):
            failure = "trial_failed"
        except (ValueError, TypeError, KeyError, IndexError, RecursionError):
            failure = "invalid_report"
        if failure:
            break
    failures = int(failure is not None)
    return dict(profile=profile, production=False, requested=count, attempted=len(samples) + failures,
                succeeded=len(samples), failures=failures, failure_code=failure, samples=samples,
                percentile_method="nearest-rank; successful trials only", summary=summarize(samples,profile))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("assets", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--count", type=int, choices=range(1, 21), default=5)
    cli.add_argument("--vsock",action="store_true")
    args = cli.parse_args(argv)
    if not args.assets.is_dir():
        cli.error("assets directory required")
    # Reserve the new destination before starting any trials. Never overwrite prior evidence.
    try:
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError:
        cli.error("new writable output required")
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        report = series(args.assets, args.count, args.vsock)
        json.dump(report, out, sort_keys=True, indent=2, allow_nan=False)
        out.write("\n")
    if report["failures"]:
        print("Stopped after", report["attempted"], "trials:", report["failure_code"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
