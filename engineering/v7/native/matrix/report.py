"""Report medians across five trials, with all worker CPU charged."""
import json
from pathlib import Path
from statistics import median

data = json.loads(Path(__file__).with_name("results.json").read_text())
for n in (1, 16, 64):
    for mode in ("current", "fast", "go", "pgo", "rust"):
        rows = [r for r in data["runs"] if r["mode"] == mode and r["workers"] == n]
        if sorted(r["rep"] for r in rows) != list(range(5)) or any(
                r["verified_batches"] != 1000 for r in rows):
            raise ValueError(mode, n)
        rate = median(r["records_s"] for r in rows)/1e6
        cpu = median(r["cpu_s"] for r in rows)*10
        rss = median(r["rss_kib"] for r in rows)/1024
        p95, p99 = [median(r["p50_p95_p99_ns"][i] for r in rows)/1000 for i in (1, 2)]
        cost = cpu*1000/3600*.05
        print(f"|{n}|{mode}|{rate:.2f}|{p95:.0f}|{p99:.0f}|{rss:.1f}|{cpu:.3f}|{cost:.4f}|")
