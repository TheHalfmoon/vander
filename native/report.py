"""Render the compact comparative tables from a successful run."""
import json
import sys
from statistics import median

with open(sys.argv[1], encoding="utf8") as stream:
    data = json.load(stream)

print("|Kernel|Workers|Python|Specialized|Go|Rust|C|")
print("|---|---:|---:|---:|---:|---:|---:|")
runs = {}
for label, variants in data["results"].items():
    for i, count in enumerate((1, 4)):
        row = [label, str(count)]
        for mode in ("current", "fast", "go", "rust", "c"):
            if mode not in variants:
                row.append("—")
                continue
            trial = variants[mode][i]
            batches = trial["batches_s"]
            p99 = trial["p50_p95_p99_ns"][-1]/1000
            row.append(f"{batches:.0f} / {p99:.0f}")
            runs.setdefault(mode, []).extend(trial["runs"])
        print("|"+"|".join(row)+"|")
print()
print("|Mode|Ready ms|CPU ms|RSS KiB|Peak KiB|Build s|Bytes|")
print("|---|---:|---:|---:|---:|---:|---:|")
for name, rows in runs.items():
    ready = median(r["ready_ns"] for r in rows)/1e6
    cpu = median(r["cpu_s"] for r in rows)*1000
    rss = median(r["rss_kib"] for r in rows)
    peak = max(r["peak_kib"] for r in rows)
    build = data["builds"].get(name)
    artifact = f"{build['ns']/1e9:.3f}|{build['bytes']}" if build else "—|—"
    print(f"|{name}|{ready:.2f}|{cpu:.2f}|{rss:.0f}|{peak}|{artifact}|")
