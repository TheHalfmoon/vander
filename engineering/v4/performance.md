# Firecracker HTTP performance · 1 January 2027

**Trusted development guest only.** The [study](bench.py) executes the real Python SDK over loopback HTTP with a single MicroVM service and a fresh SQLite database per cohort. Every task gets a new delegated scope, VMM and guest. The client writes data.json, obtains a summary, pauses, restores in a replacement process, checks the previous result in RAM, changes the input, verifies sequence 2, terminates and fetches usage and the task receipt. A post-timing check independently reconciles per-phase CPU, memory, stored bytes, integer tariff and the receipt. There is no simulator fallback.

The [sanitized records](perf.json) contain the two cohorts, source digests, kernel, Python and SQLite versions, every per-task observation and nearest-rank p50/p95/p99. One outstanding journey at a time. The account, database and service persist between tasks in a cohort. This includes growing receipt history. Results omit startup of the HTTP service itself and key issuance. A failed journey ends the cohort. The throughput clock includes sample reconciliation and pacing to respect the unmodified 600 request/minute admission limit. Per-task timers exclude that pacing.

## Decision

**The SDK misses both latency targets in both cohorts.** Cold p95 was 4.25 s and 4.55 s against 1 s. Resume p95 was 528 ms and 527 ms against 500 ms. Inside the supervisor, process-to-challenge cold p95 was 827 ms on the Windows mount and 1,215 ms on Linux tmpfs. Verified restore p95 was 441 and 446 ms respectively. Excluding the first three mounted trials, the 17 remaining cold and restore maxima were 827 and 441 ms. These measurements do not establish an SLO.

|Observation|Windows mount|Linux tmpfs|
|---|---:|---:|
|Completed / attempted|20 / 20|20 / 20|
|Journey failure rate|0%|0%|
|Wall time including pacing|143.81 s|144.88 s|
|Pacing between journeys|53.95 s|53.84 s|
|Successful journeys per minute|8.345|8.283|
|Maximum VMM memory peak|353.34 MiB|353.57 MiB|
|Peak controller + SDK process RSS|36,460 KiB|36,536 KiB|
|Full snapshot bytes per pause|268,449,007|268,449,007|
|Mean shadow µUSD per success|7.00|8.35|

Moving only the source tree cut median SDK create latency by about 12% but full-task p95 increased by 5.2%. Leave placement unchanged. The temporary Linux source copy was removed and absence verified. Prioritize a single verified, immutable initramfs per toolchain, kernel and module set with revalidation before boot. Both runs rebuilt it per trial and staged verified input files from the same Windows mount. A warm VM pool would introduce idle memory, billing and stale guest state. Test prebuilt inputs first. Neither a pool nor an alternate kernel was exercised here.

For restore, rechecking the snapshot digest took 256–265 ms at median while the load API took about 5 ms. Keep verification and measure faster trusted storage before introducing incremental chains. Current RAM restoration uses a file mapping with disposable full snapshots. The median first command took 2–3 ms over vsock but the SDK waited about 103 ms for completion. Evaluate bounded completion notifications before increasing polling frequency or changing connection management. The existing client opens a connection per request and made 60–61 calls per task at median. Raising concurrency would change queueing and admission pressure and was outside this serial comparison.

## Reproduction

Use the [trusted WSL prerequisites and asset staging](../v3/wsl.md) with the verified kernel, modules and Firecracker release. Run from the same checkout under an unprivileged Ubuntu user with working KVM and delegated cgroups. Leave the asset directory on its original filesystem for both runs. Neither cohort changes kernel settings or service limits. Each command emits one cohort as JSON on stdout and progress on stderr. Archive them under the keys `windows_mount` and `linux_tmpfs` respectively.

```sh
python3 -B engineering/v4/bench.py --assets ../dev-assets --count 20
python3 -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil, subprocess
assets = Path("../dev-assets").resolve(strict=True)
with TemporaryDirectory(dir="/tmp") as tmp:
    for tree in ("clients", "control", "docs/vander", "lab", "supply", "runtime", "runner", "engineering/v4"):
        for source in Path(tree).rglob("*"):
            if (source.is_file() and not source.is_symlink() and source.name != "perf.json"
                    and source.suffix in (".py", ".json", ".sql", ".c")):
                target = Path(tmp)/source
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
    subprocess.run(["python3", "-B", "engineering/v4/bench.py", "--assets", str(assets),
                    "--count", "20"], cwd=tmp, check=True)
PY
```

## Latency

Values in milliseconds. Each cell is p50 / p95 / p99 across 20 completed tasks. At n=20 the p95 is the second-largest observation and p99 is the maximum. The first three mounted trials overlapped other testing. The second cohort followed the first on the same shared WSL host. This fixed ordering cannot isolate caching or background scheduling. The only deliberate change was moving the application sources from the Windows mount to Linux tmpfs. The repeated compilation, asset verification and pinned assets were retained.

|Step|Windows mount|Linux tmpfs|
|---|---:|---:|
|SDK create through ready|2589.37 / 4245.27 / 4341.53|2279.49 / 4546.45 / 4725.86|
|Stage, verify and compile guest inputs|1242.80 / 2227.24 / 2312.95|1348.43 / 3185.55 / 3642.93|
|VMM launch through API readiness|22.47 / 43.24 / 46.42|27.92 / 43.07 / 46.15|
|Configure and start VM|59.50 / 82.52 / 92.94|62.71 / 123.26 / 175.44|
|Start acknowledgement to serial READY|475.98 / 665.83 / 706.13|531.00 / 1028.54 / 1382.13|
|Wait for first advancing tick|52.26 / 52.73 / 54.29|52.34 / 62.94 / 63.49|
|Cold vsock challenge|2.12 / 3.28 / 3.93|2.42 / 5.56 / 8.83|
|Cold process through challenge|639.48 / 826.58 / 840.68|665.59 / 1215.04 / 1605.65|
|First SDK file write|5.72 / 8.38 / 8.92|6.14 / 9.01 / 70.32|
|First guest computation via vsock|2.08 / 2.48 / 2.85|2.40 / 7.41 / 7.86|
|First command SDK completion wait|103.19 / 105.20 / 105.48|103.65 / 107.30 / 109.64|
|First event stream read|2.84 / 5.45 / 5.90|3.07 / 7.03 / 8.55|
|Create through first output and exit|2705.51 / 4364.76 / 4459.69|2396.75 / 4663.92 / 4846.56|
|SDK pause|625.47 / 738.08 / 741.41|628.69 / 948.43 / 951.88|
|Quiesce and capture cutoff|1.93 / 3.80 / 4.59|2.21 / 4.26 / 4.68|
|Create full snapshot|240.75 / 317.41 / 342.87|258.59 / 379.70 / 396.90|
|Reap original VMM|64.37 / 76.09 / 114.40|64.45 / 114.66 / 118.33|
|Seal snapshot with digests|283.03 / 348.49 / 407.17|284.91 / 421.13 / 476.33|
|SDK resume|421.48 / 528.28 / 529.48|419.04 / 526.60 / 527.64|
|Replacement VMM through API readiness|25.50 / 38.02 / 43.92|27.45 / 39.04 / 47.77|
|Recheck state and memory digests|256.07 / 353.30 / 376.52|265.31 / 379.27 / 392.58|
|Snapshot load API and state check|4.58 / 10.48 / 11.62|5.00 / 6.71 / 6.91|
|Unpause VM and check state|1.76 / 3.73 / 4.49|1.87 / 4.35 / 7.70|
|Wait for restored tick and no reboot|22.32 / 62.83 / 72.44|41.28 / 42.13 / 51.95|
|Restored vsock challenge|6.00 / 12.93 / 14.64|6.70 / 11.45 / 13.26|
|Replacement process through challenge|317.44 / 441.10 / 444.58|349.49 / 446.19 / 470.89|
|Read previous result via vsock|2.05 / 4.70 / 9.93|2.53 / 6.07 / 13.76|
|Second guest computation via vsock|5.48 / 12.05 / 23.51|6.61 / 17.49 / 22.92|
|SDK terminate|211.14 / 216.20 / 313.29|212.64 / 318.65 / 335.92|
|Final receipt|3.50 / 5.24 / 5.63|3.78 / 6.76 / 7.85|
|Service request handlers combined|76.04 / 92.15 / 101.86|78.80 / 121.63 / 140.05|
|SQLite open and lock combined|24.59 / 27.33 / 38.49|24.53 / 36.38 / 36.89|
|Transaction bodies combined|73.10 / 79.62 / 85.58|69.56 / 109.17 / 121.88|
|SQLite commit and close combined|11.53 / 14.78 / 14.93|11.23 / 16.45 / 25.65|
|SDK HTTP less service handlers|120.61 / 155.40 / 166.04|121.72 / 370.81 / 464.30|
|Client thread CPU|58.38 / 77.64 / 79.11|57.41 / 82.31 / 87.98|
|Service and driver process CPU|215.62 / 266.55 / 273.76|218.01 / 336.18 / 374.61|
|VMM cgroup CPU|905.40 / 1098.22 / 1159.70|978.76 / 1632.93 / 2041.04|
|Create through final receipt|4211.91 / 6062.73 / 6084.77|4078.43 / 6377.53 / 6473.05|

## Reading the numbers

* Cold and restore internal spans start just before the admission check and process launch. Cold ends after serial READY, a fresh tick and a fresh vsock response. The [V3 study](../v3/wsl.md) timed its cold response before waiting for the tick. The new workload also performs real integer computation after readiness. Restore includes a second process, digest verification, the load and resume calls, a tick past the saved cutoff, a reboot check, unlinking the restored snapshot and a fresh challenge. The profiles differ enough to preclude a paired speedup estimate.
* The kernel interval starts after the start API and state check. It includes remaining kernel startup, initramfs setup and module initialization up to the observed READY line. Some kernel work can overlap the API call. Firecracker maps the memory file on load and can fault pages later. The load API, unpause, tick and first subsequent operation bracket that work. There is no independent time for copying all RAM or a kernel-only trace.
* Transaction totals include foreground and worker operations, and may overlap HTTP time. The transaction body includes application work. The transport residual subtracts service request-handler time from the client's HTTP intervals. It includes loopback sockets, framing, JSON, scheduling and SDK code. Waiting between polls falls outside it. Client thread CPU includes assertions and driver bookkeeping. The combined process CPU includes the client and server, excludes child processes and must not be added to client CPU. The VMM counter covers both generations, separately from build and supervisor CPU.
* This is a closed-loop development measurement at one live guest, one vCPU and 256 MiB configured RAM. There is no concurrent density or saturation test here. The observed memory peak includes cgroup-accounted cache. A snapshot is measured by logical file size. The shadow tariff does not account for idle capacity, the compiler, sidecar, support or hardware costs. No paid infrastructure or live billing was used.
