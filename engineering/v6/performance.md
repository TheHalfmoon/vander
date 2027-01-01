# Trusted guest startup and restore · 1 January 2027

**Prepared cold p95 missed the 1,000 ms target.** The default controller now builds once per process and verifies each guest's private copy. Median SDK startup fell from 2,109 ms to 1,027 ms on this host. Staging an empty sidecar ahead of demand brought the median to 644 ms. Two slow boots raised its p95 to 1,347 ms. No commercial latency commitment follows from this experiment.

## What changed

[Template and guest staging](../../lab/cell.py) use an isolated compiler environment and the original pins for the kernel, modules, Firecracker and jailer. The reviewed local guest source and toolchain remain trusted. The controller retains the generated initrd digest in memory and seals all four images against writing, shrinking, growing and removing seals. Their combined size was 78,301,800 bytes. Rebuilding happens on controller restart. There is no persistent cache, downloadable image, shared guest RAM or disk. Each new sidecar opens independent file descriptions, checks seals and size, copies into a private directory and checks each final SHA-256 before execution. Descriptor lifetime bounds the anonymous cache even on controller death. The acquired assets remain the operator's responsibility.

[MicroVM.pre_stage()](../../control/microvm.py) is an optional local controller call for anticipated demand. It permits one empty preparation slot, expires three seconds after launch and consumes the slot at most once. The controller serializes claim, shutdown and expiry. The slot has no customer, Firecracker process, running guest or snapshots. The normal worker still commits a scope binding before boot, including when restoring a fork. Expired preparations close before fresh staging. Operator staging costs do not debit tenants. Normal shadow metering begins at boot. This profile still requires the unprivileged delegated development scope and the trusted fixed guest. The jailer is verified but unused.

## Observed results

Times in ms are pooled nearest-rank p50 / p95 / p99 across two runs per row. Each row has fewer than 20 samples, so p95 and p99 both select the slowest trial. Task throughput includes prefetch, staging and any pacing. Serial tasks include input, first guest result, pause, restore, previous-result verification, second input and result, stop, usage and receipt. Parallel tasks instead ran eight validated commands per guest with a two-party barrier after both starts. Two pairs per run give 64 validated parallel commands. This is a short concurrency drill. It cannot establish endurance or maximum density.

|Path and samples|SDK ready|First output from request|SDK resume|Task from request|Tasks/min|
|---|---:|---:|---:|---:|---:|
|Unprepared, 8 · [A](bench-unprepared-1.json) [B](bench-unprepared-2.json)|2109 / 2409 / 2409|2183 / 2481 / 2481|406 / 487 / 487|3623 / 4048 / 4048|16.0|
|Cached cold, 12 · [A](bench-prepared-1.json) [B](bench-prepared-2.json)|1027 / 1200 / 1200|1089 / 1239 / 1239|407 / 486 / 486|2499 / 2781 / 2781|24.1|
|Staged cold, 12 · [A](bench-staged-1.json) [B](bench-staged-2.json)|644 / 1347 / 1347|725 / 1433 / 1433|412 / 586 / 586|2156 / 3056 / 3056|22.5|
|Existing reservation checkout, 12 · [A](bench-warm-1.json) [B](bench-warm-2.json)|3 / 6 / 6|55 / 124 / 124|405 / 571 / 571|1378 / 1733 / 1733|24.7|
|Two concurrent, 8 · [A](bench-parallel-1.json) [B](bench-parallel-2.json)|965 / 1045 / 1045|—|—|1732 / 1851 / 1851|68.9|

The warm benchmark reserves a real box for the same SDK client ahead of demand, then consumes it once with an authenticated READY lookup. It cannot transfer between customers. Its checkout met 300 ms, but creating the reservation took 955 / 1334 / 1334 ms. Including that work, readiness took 958 / 1336 / 1336 ms. The reservation and billed interval begin during prefetch. There is no general warm pool admission claim. Empty sidecar preparation took 334 / 473 / 473 ms and its inclusive readiness took 1018 / 1667 / 1667 ms. Controller-level template construction across all ten runs took 1,101–2,070 ms before requests. The unprepared control paid this service startup too and bypassed the template for every request.

Across 44 serial restorations, 42 took under 500 ms. Combined p50 / p95 / p99 was 406.247 / 499.864 / 586.330 ms. Warm and staged tails individually missed 500 ms. Full snapshot rehash alone took a median of 267 ms on the cached cold path. The same path spent 149 ms median on private preparation versus 1,131 ms unprepared. Median boot through verified ping was 618 ms cached. The raw files report process, API configuration, kernel through guest readiness, first tick, challenge, SDK calls, API handler, transaction timing, snapshot load and VSOCK. Kernel and PID 1 initialization share a timer. HTTP minus server time estimates transport plus SDK overhead. Nested timings overlap.

|Path|VMM CPU ms p50 / p95|Maximum child RSS KiB|Child input blocks per cohort|
|---|---:|---:|---:|
|Unprepared|924 / 1221|99664|760190|
|Cached cold|847 / 968|99568|152038|
|Staged cold|832 / 1603|99572|152038|
|Existing reservation|789 / 1227|99648|152038|
|Two concurrent|536 / 584|99332|152038|

The maximum SDK plus controller RSS was 38,980 KiB. Serial VMM cgroup memory peaks were about 353 MiB including snapshot work. Linux getrusage reported zero block outputs on tmpfs, which still incurred memory traffic. Child RSS measures the largest reaped child, not total concurrent memory. Input blocks are kernel accounting units and cannot quantify physical storage cost. Raw JSON includes separate process and child CPU, wall time, shadow spend, VMM memory and hashes.

There were zero observed task failures in 52 attempts. Under independent equal-risk trials the exact one-sided 95% upper failure bound would be 5.60% overall, 22.1% for twelve attempts and 31.2% for eight. These are illustrative only. The cohorts share a workstation, have different operations and were run in sequence. Estimated tails remain uncertain.

## Replay

Use the [Ubuntu prerequisites and pinned assets](../v3/wsl.md), native private Linux checkout, ordinary account, 12 logical CPUs in this run, Python 3.14.4 and WSL2 kernel 6.18.33.1. The asset source was mounted on DrvFS. Python imports ran from native temporary storage. Changing placement affects the comparison. Always inspect per-run source hashes. The first eight cohorts preceded the opt-in pre-stage extension. The final two exercised that extension. Early development probes are excluded.

```sh
export VANDER_CELL_ASSETS=/absolute/path/to/dev-assets
python3 -B -m unittest lab.test_template lab.test_pre_stage control.test_microvm
# Run each combination twice. Use separate output files.
python3 -B engineering/v6/bench.py "$VANDER_CELL_ASSETS" unprepared 4
python3 -B engineering/v6/bench.py "$VANDER_CELL_ASSETS" prepared 6
python3 -B engineering/v6/bench.py "$VANDER_CELL_ASSETS" staged 6
python3 -B engineering/v6/bench.py "$VANDER_CELL_ASSETS" warm 6
python3 -B engineering/v6/bench.py "$VANDER_CELL_ASSETS" parallel 2
```

[Benchmark](bench.py) extends the [V4 instrumented SDK journey](../v4/bench.py). Local tests cover seal enforcement, independent copies, wrong digest, unsealed input, expiration, duplicate stage refusal, single-use transfer, independent second channel and shutdown. The drill has no hostile workloads, routed traffic, multi-host scheduler or production-isolation qualification.
