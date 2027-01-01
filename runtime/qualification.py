"""Read-only hardware acceptance suite. No dispatch authority."""
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import shutil
import sys

from .host import probe
from .meter import read_cpu


@dataclass(frozen=True)
class Profile:
    boot: str
    kernel: str
    sku: str
    image_sha256: str
    provider_permission: str


REQUIRED = ("linux", "arch", "page", "physical", "unprivileged", "tun", "kvm",
            "free_ram", "smt_off", "controllers", "delegation_candidate",
            "cores", "memory", "kernel_version", "virtualization", "cpu_counter",
            "storage", "firecracker", "jailer")


def inventory() -> dict:
    result = probe()
    if sys.platform != "linux":
        return result
    flags = result["checks"]
    flags.update({name: False for name in REQUIRED if name not in flags})
    for tool in ("firecracker", "jailer"):
        flags[tool] = shutil.which(tool) is not None
    try:
        result["boot"] = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        release = result["kernel"].split(".")
        flags["kernel_version"] = tuple(map(int, release[:2])) >= (6, 8)
        result["available_cpus"] = len(os.sched_getaffinity(0))
        flags["cores"] = result["available_cpus"] >= 16
        data = Path("/proc/cpuinfo").read_text().split("\n\n")[0]
        cpu = dict(line.split(":", 1) for line in data.splitlines() if ":" in line)
        cpu = {k.strip(): v.strip() for k, v in cpu.items()}
        result["sku"] = cpu["model name"]
        result["microcode"] = cpu.get("microcode")
        features = set(cpu["flags"].split())
        flags["virtualization"] = bool({"vmx", "svm"} & features)
        flags["physical"] &= "hypervisor" not in features
        result["memory_mib"] = int(Path("/proc/meminfo").read_text().split()[1]) // 1024
        flags["memory"] = result["memory_mib"] >= 120 * 1024
        result["root_free_gib"] = shutil.disk_usage("/").free // 2**30
        flags["storage"] = result["root_free_gib"] >= 32
        scope = Path("/sys/fs/cgroup")
        first = read_cpu(scope)
        flags["cpu_counter"] = read_cpu(scope) >= first
    except (OSError, ValueError, KeyError, IndexError):
        flags["inventory_complete"] = False
    return result


def blockers(report: dict, profile: Profile | None = None, verify=None) -> list[str]:
    """Verifier belongs to an independent enrollment service, absent by default."""
    checks = report.get("checks", {})
    missing = [name for name in REQUIRED if checks.get(name) is not True]
    if report.get("kvm_api") != 12:
        missing.append("api12")
    if not report.get("microcode") or checks.get("inventory_complete") is False:
        missing.append("inventory")
    if (not profile or not profile.boot or not profile.provider_permission
            or not re.fullmatch("[0-9a-f]{64}", profile.image_sha256)
            or any(getattr(profile, k) != report.get(k) for k in ("boot", "kernel", "sku"))
            or verify is None or verify(asdict(profile)) is not True):
        missing.append("approved_profile")
    return missing


if __name__ == "__main__":
    result = inventory()
    result["blockers"] = blockers(result)
    result.pop("boot", None)
    print(json.dumps(result, sort_keys=True))
    sys.exit(2 if result["blockers"] else 0)
