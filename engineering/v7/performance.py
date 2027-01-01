"""Validate each V7 cohort against the exact historical source."""
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import subprocess

BASE = "27c56ffbd8d1f47c7c0050ce14ca2bc7e88e76d9"
HERE = Path(__file__).resolve().parent


def stats(rows, key):
    values = sorted(row[key] for row in rows)
    return [round(values[ceil(len(values)*p)-1]/1000, 2) for p in (.50, .95, .99)]


def cohort(revision, prefix, sizes):
    pooled = []
    for mode, n in sizes:
        data = json.loads((HERE/f"{prefix}-{mode}.json").read_bytes())
        assert data["mode"] == mode and data["failures"] == 0
        assert data["requested"] == len(data["samples"]) == n
        assert len(data["source"]) == 6
        for path, digest in data["source"].items():
            blob = subprocess.check_output(["git","show",revision+":"+path],cwd=HERE.parents[1])
            assert sha256(blob).hexdigest() == digest, path
        rows = data["samples"]
        pooled.extend(rows)
        print(mode, n, "ready ms", stats(rows, "create_ready_us"),
              "output ms",stats(rows,"to_output_us"), "VMM CPU ms", stats(rows,"vmm_cpu_us"),
              "controller + client RSS KiB", data["controller_sdk"]["peak_rss_kib"])
    resumed = [r for r in pooled if "resume_us" in r]
    print(len(resumed),"resumes",stats(resumed,"resume_us"),
          sum(r["resume_us"] < 500000 for r in resumed),"below 500 ms")
    cpu = sum(r["vmm_cpu_us"] for r in pooled)/1e6
    spend = sum(r["spent_u"] for r in pooled)
    print("Peak KiB",max(r["peak_kib"] for r in pooled), "CPU seconds",cpu,
          "shadow units",spend,"CPU only USD/core hour",round(spend*.0036/cpu,6))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    print("Historical baseline")
    cohort(BASE, "run", (("unprepared",10), ("prepared",20), ("staged",20), ("warm",20)))
    print("Separate guardian rehearsal")
    cohort("587c3097b767e8063dc8af9413967f554532c583", "guard",
           (("prepared",5), ("staged",5), ("warm",5)))
