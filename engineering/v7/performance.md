# V7 development measurements before guardian integration

The [recalculator](performance.py) checks six historical file digests per cohort against 27c56ffbd8d1f47c7c0050ce14ca2bc7e88e76d9. Run python -B engineering/v7/performance.py from a full history checkout. Reproduce in an ordinary Ubuntu WSL2 account from a private native Linux archive of that commit with python3 -B engineering/v6/bench.py ABSOLUTE_ASSETS MODE N. Use the row order below. 12 logical CPUs, SMT enabled, about 7 GiB available, one guest at a time, no delegated IO controller. Other development work shared the host. Timings cannot isolate a code change. The guardian adds another process and authentication steps after this measurement.

|Mode|Tasks|Ready p50 / p95 ms|First output p50 / p95 ms|VMM CPU p50 / p95 ms|SDK + controller peak KiB|
|---|---:|---:|---:|---:|---:|
|[Prepared](run-prepared.json)|20|1361 / 1825|1461 / 1874|1208 / 1600|38756|
|[Staged](run-staged.json)|20|645 / 876|725 / 948|862 / 1149|38800|
|[Unprepared](run-unprepared.json)|10|4264 / 5823|4330 / 5906|1033 / 1291|38616|
|[Reserved](run-warm.json)|20|3.35 / 4.54|60.97 / 90.02|942 / 1185|39036|

70 real tasks completed. Nearest rank across 70 restores gave p50 414.90 ms, p95 585.10 ms and p99 659.26 ms. Twelve missed 500 ms. The V6 16-restore cohort had p95 569.5 ms. Neither establishes the production tail. The reserved measurement starts after creation of an exclusive paid-up-front sandbox in the shadow ledger. Staging moves empty sidecar work outside the request. Count provisioning and idle time when sizing capacity. Peak VM cgroup usage reached 362296 KiB.

543 shadow microdollars over 72.81392 VMM CPU seconds imply $0.026847 per occupied core-hour at zero other costs. At $0.03 the CPU alone costs 607 microdollars, leaving a loss of 64 before idle capacity, storage, RAM, supervision, network and support. These are sensitivity estimates with zero collected revenue. See [V6 subscription sensitivity](../v6/economics.md) for the separate self-hosted and BYOC hypotheses. Keep pricing and production performance on hold.

## Separate guardian rehearsal

At 587c3097b767e8063dc8af9413967f554532c583 a Linux-native private tree ran the same driver for five trials in each of three modes. Use the earlier command with count 5. All fifteen tasks completed. The nearest-rank p95 is the maximum of five observations per mode. Do not infer a production tail or a speedup attributable to the guardian. Earlier and current cohorts used different storage and background loads.

|Mode|Ready median / max ms|Output median / max ms|VMM CPU median / max ms|
|---|---|---|---|
|[Prepared](guard-prepared.json)|1345.97 / 2427.26|1421.22 / 2506.63|1208.32 / 2292.11|
|[Staged](guard-staged.json)|635.08 / 874.77|683.24 / 916.02|751.95 / 1071.74|
|[Already reserved](guard-warm.json)|2.65 / 4.90|70.97 / 79.35|735.39 / 1165.41|

Restore median 406.18 ms, p95 513.96 ms. Thirteen of fifteen finished under 500 ms. Peak 361856 KiB. CPU usage 14.636672 seconds. The local ledger recorded 108 micro-USD, giving a CPU-only hypothetical ceiling of USD 0.026563 per busy core-hour before other costs. Neither prefetch nor staging is free. Ready latency in the reserved mode excludes preparation. Keep performance and economics on hold.
