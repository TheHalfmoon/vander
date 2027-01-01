"""Recompute the decision table and price sensitivity from a run."""
import json
from pathlib import Path
from statistics import median

results = json.loads(Path(__file__).with_name("results.json").read_bytes())
for mode in ("inline", "pipe", "go", "rust", "c"):
    rows = [r for r in results["runs"] if r["mode"] == mode]
    throughput = median(r["records_s"] for r in rows)
    cpu = median((r["parent_cpu_ns"] + r["worker_cpu_ns"]) / len(r["latency_ns"])
                 for r in rows) / 1000
    if mode == "inline":
        baseline = cpu
    # USD per billion records at $0.05/core-hour.
    savings = (baseline - cpu) * 1000 / 3600 * .05
    latency = [median(r["p50_p95_p99_ns"][i] for r in rows)/1000 for i in range(3)]
    print(mode, *(round(x, 2) for x in (throughput, cpu, *latency,
          median(r["ready_ns"] for r in rows)/1e6,
          max(r["parent_peak_kib"] for r in rows),
          max(r["worker_peak_kib"] for r in rows), savings)))
