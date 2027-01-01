"""Recompute WSL development results in a full checkout."""
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from engineering.v7 import performance as audit

REV = "2feea0699b5a7ac03e45b6e80c4dc0a0fa08afca"
SIZES = (("unprepared",10), ("prepared",20), ("staged",20), ("warm",20))


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    audit.HERE = HERE
    audit.cohort(REV, "run", SIZES)
    ref = json.loads((HERE/"run-prepared.json").read_bytes())
    for mode, n in SIZES + (("parallel",3),):
        data = json.loads((HERE/f"run-{mode}.json").read_bytes())
        assert data["mode"] == mode and data["requested"] == n and data["failures"] == 0
        assert data["source"] == ref["source"] and data["initrd_sha256"] == ref["initrd_sha256"]
        rows = data["samples"]
        assert len(rows) == n*(2 if mode == "parallel" else 1)
        print(mode, "tasks/min", data["tasks_per_min"])
        for key in ("create_ready_us","full_ready_us","boot_kernel_to_ready_us","first_vsock_us",
                    "pause_us","resume_verify_us","resume_us","stop_us","task_us"):
            if key in rows[0]:
                print(key, "ms", audit.stats(rows,key))


if __name__ == "__main__":
    main()
