"""Collect a bounded, publication-safe development report from a clean local replay."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SUITES = ("lost_meter", "witness", "supply", "pg18", "control", "accounting",
          "edge", "wake", "catalog", "volume", "placement", "fleet", "provider",
          "commercial", "capture", "takeover", "migration", "terminal")
COUNTS = (2, 10, 35, 21, 41, 69, 27, 14, 8, 7, 11, 10, 21, 25, 1, 6, 16, 13)


def require(condition, label):
    if not condition:
        raise ValueError(label)


def collect(log):
    counts = tuple(map(int,re.findall(r"^Ran (\d+) tests? in ",log,re.M)))
    require(counts == COUNTS and len(re.findall("^OK$",log,re.M)) == len(counts),"Python coverage")
    require(not re.search(r"^(FAILED|ERROR|FAIL|SKIP)|skipped=",log,re.M),"replay incomplete")
    for name, expected in (("tests",14),("pass",14),("skipped",0),("cancelled",0),("fail",0),("todo",0)):
        require(re.findall("^ℹ "+name+r" (\d+)$",log,re.M)==[str(expected)],"Node "+name)
    require("PASS e2b-python@2.68.1 daytona-api@v0.190.0 firecracker-dev" in log,"SDK transport")
    rows = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
    require(len(rows)==5,"standalone drills")
    grant,direct,http,scope,installed = rows
    require(grant == dict(reaped=True,deliveries=1,denials=4,production=False),"grant")
    require(direct["replay"] is True and direct["reference_cpu_us"]==direct["usage"]["cpu_us"],"direct")
    require(http["replay"] is True and http["difference_u"]==http["cpu_delta_us"]==0
            and http["posted_u"]==http["shadow_u"],"meter")
    require(scope["removed"] is True and scope["launch"]=="HOLD" and scope["denied"]>0
            and scope["throttled"]>0 and scope["delegation"]["observed"] is True,"delegation")
    flags = "external_predecessor rollback_admission guest_exercised desktop restored removed shared_browser_sdk installed_catalog idle_wake signed_return guest_pty".split()
    require(all(installed[k] is True for k in flags),"installed coverage")
    require(installed["rejected_omissions"]==10 and installed["sandbox_states"]=={"TERMINATED":5},"teardown")
    manifests = json.loads((HERE/"packages.json").read_bytes())
    for name, field in (("current","package_sha256"),("previous","previous_sha256")):
        require(installed[field]==manifests[name]["sha256"],"package "+name)
    metrics = dict(samples=installed["samples"],net_u=installed["net_u"],http_u=http["posted_u"],
                   direct_samples=direct["count"],http_samples=http["count"],
                   pids_denied=scope["denied"],throttled=scope["throttled"])
    require(all(type(n) is int and n>=0 for n in metrics.values()),"metric")
    require(min(metrics["samples"],metrics["direct_samples"],metrics["http_samples"])>0,
            "empty metering evidence")
    return dict(profile="trusted WSL development",release="HOLD",python=dict(zip(SUITES,counts)),
                python_executions=sum(counts),node_executions=14,failed=0,skipped=0,
                measured=metrics,installed_checks=flags,terminated=5,omissions_rejected=10,
                package=manifests["current"]["sha256"],prior=manifests["previous"]["sha256"])


def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT,text=True).strip()


def clean():
    require(not git("status","--porcelain","--ignored","-uall"),"checkout must be clean")
    return git("rev-parse","HEAD")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New report outside the checkout")
    args = parser.parse_args()
    require(os.environ.get("VANDER_EDGE_PYTHON"),"Windows browser required")
    require(not args.output.resolve().is_relative_to(ROOT) and not args.output.exists(),"output")
    revision = clean()
    run = subprocess.run(["sh","engineering/v8/replay.sh"],cwd=ROOT,stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT,env=dict(os.environ,NO_COLOR="1"))
    if run.returncode:
        sys.exit("Replay failed. Rerun replay.sh privately for diagnostic output.")
    result = collect(run.stdout.decode("utf8"))
    require(revision==clean(),"checkout changed")
    with args.output.open("x",encoding="utf8") as out:
        json.dump(dict(result,revision=revision),out,indent=2)
        out.write("\n")
