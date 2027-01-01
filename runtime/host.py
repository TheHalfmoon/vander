"""Read-only capability report. No host mutations, no guest boot."""
import json
import os
from pathlib import Path
import platform
import stat
import sys


def probe():
    checks = {}
    report = {"os": sys.platform, "arch": platform.machine(), "checks": checks,
              "launch": "HOLD"}
    checks["linux"] = sys.platform == "linux"
    if not checks["linux"]:
        return report
    import fcntl
    checks["arch"] = platform.machine() == "x86_64"
    checks["page"] = os.sysconf("SC_PAGE_SIZE") == 4096
    report["kernel"] = platform.release()
    checks["physical"] = "microsoft" not in report["kernel"].lower()
    checks["unprivileged"] = os.geteuid() != 0
    for name in ("tun", "kvm"):
        path = "/dev/kvm" if name == "kvm" else "/dev/net/tun"
        try:
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
            try:
                checks[name] = stat.S_ISCHR(os.fstat(fd).st_mode)
                if name == "kvm":
                    report["kvm_api"] = fcntl.ioctl(fd, 0xae00, 0)
                    checks[name] &= report["kvm_api"] == 12
            finally:
                os.close(fd)
        except OSError as exc:
            checks[name] = False
            report[name + "_errno"] = exc.errno
    try:
        line = next(s for s in Path("/proc/meminfo").read_text().splitlines()
                    if s.startswith("MemAvailable:"))
        report["free_mib"] = int(line.split()[1]) // 1024
        checks["free_ram"] = report["free_mib"] >= 12288
    except (OSError, ValueError, StopIteration):
        checks["free_ram"] = False
    try:
        checks["smt_off"] = Path("/sys/devices/system/cpu/smt/active").read_text().strip() == "0"
    except OSError:
        checks["smt_off"] = False
    try:
        sub = next(s[3:] for s in Path("/proc/self/cgroup").read_text().splitlines()
                   if s.startswith("0::/"))
        root = Path("/sys/fs/cgroup")
        scope = (root / sub.lstrip("/")).resolve()
        if not scope.is_relative_to(root):
            raise ValueError("unknown namespace")
        checks["controllers"] = {"cpu", "memory", "pids", "io"} <= set(
            (scope / "cgroup.controllers").read_text().split())
        checks["delegation_candidate"] = os.access(scope / "cgroup.subtree_control", os.W_OK)
    except (OSError, ValueError, StopIteration):
        checks["controllers"] = False
    return report


if __name__ == "__main__":
    result = probe()
    print(json.dumps(result, sort_keys=True))
    sys.exit(0 if all(result["checks"].values()) else 2)
