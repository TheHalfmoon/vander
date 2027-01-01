# WSL development performance and cost

Run python3 -B engineering/v8/performance.py in a full clone. The [validator](performance.py) checks six source hashes against 2feea0699b5a7ac03e45b6e80c4dc0a0fa08afca, guest hash agreement and sample counts. Reproduce with python3 -B engineering/v6/bench.py ASSETS MODE COUNT. These samples precede later wake fencing changes. The shared WSL host had background work, including other drills. No external traffic or billing. Nearest-rank milliseconds.

| Mode | Tasks | Ready p50 / p95 / p99 | Output p95 | VMM CPU p50 | Paced tasks/min |
|---|---:|---|---:|---:|---:|
| [Unprepared](run-unprepared.json) | 10 | 1338.54 / 1964.09 / 1964.09 | 2040.34 | 779.42 | 8.702 |
| [Prepared](run-prepared.json) | 20 | 961.55 / 1657.11 / 1661.01 | 1703.77 | 783.15 | 8.874 |
| [Staged](run-staged.json) | 20 | 656.28 / 1361.92 / 2126.20 | 1434.12 | 909.12 | 8.774 |
| [Reserved warm](run-warm.json) | 20 | 3.56 / 13.65 / 15.33 | 119.20 | 751.88 | 8.810 |
| [Three pairs](run-parallel.json) | 6 | 1212.38 / 1648.70 / 1648.70 | unmeasured | separate | 5.621 |

All tasks completed. Rate-limit pacing makes throughput unsuitable for density projections. Including prework, staged and warm p95 were 1763.79 and 1668.40 ms. The reserved handoff meets 300 ms only with capacity already paid for. Prepared startup misses 1000 ms. For prepared runs p95 kernel to ready was 940 ms, first vsock 4.19, pause 662.99, restore verification 351.12 and stop 268.37. Retain verification. Investigate kernel scheduling and duplicate reads under controlled load.

Across 70 sequential runs resume p50/p95/p99 was 412.21/501.51/580.18 ms with 65 under 500 ms. [V7 baseline](../v7/performance.py) had 58 under 500 ms, p95 585.10 ms. Prepared p95 improved from 1825.01 ms while staged p95 regressed from 876.11 ms. These samples cannot identify a causal improvement or establish an SLO.

Peak reported guest-process metric 362548 KiB, controller with SDK up to 43752 KiB. VMM CPU fell from 72.814 to 64.214 seconds across comparable task counts. At an illustrative USD 0.03/core-hour CPU alone costs 535.12 micro-USD against 478 shadow units. Break-even CPU rate USD 0.026798 before RAM, storage, networking, idle time and support. Collected revenue zero. Independent model review found best modeled physical-core margin 23.79% versus 30% target, down to −36.10% with escalated support. Require sustained isolated cohorts, independently reconciled resource counters and supplier quotes before pricing.
