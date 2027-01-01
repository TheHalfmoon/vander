# R031 · Keep pricing inline in the SQLite simulator

A process per pricing service would add deployment work and missed the performance gate. Keep Store.units in Python. This decision only covers extracting the default tariff calculation into a persistent helper. Go remains the proposed production baseline. No service imports, release artifacts or migrations change. To discard the experiment remove this directory.

## Why test the boundary

The [prior run](../../../native/measurements.json) has 3,200 meter batches and 2,560 in each of seven other paths, or 21,120 total. [Earlier analysis](../../v3/language-decision.md) shows Rust at 18,718 batches/s versus 9,242 for Python on single-worker pricing, but 16,599 versus 16,261 at four workers. The eight-cap predicate and four-slot ingestion simulation skipped real ledger changes. Lifecycle projection, scheduling, request, streaming and reconciliation microbenchmarks cannot predict guest startup or receipt cost. The new [runner](compare.py) counts prior raw timing samples, records their source digest and tests the pricing boundary inside an actual SQLite ledger path.

One seeded 96-step sequence per fresh database simulates observations of a single expected launch, including absent, wrong and duplicate observations. The harness calls runtime.adapter.reconcile and Store.reserve, settle and release. Each step includes connection, transaction and commit or rollback. It leaves a hold on uncertainty. Two refusals exercise one below the minimum and a renewed request after an exact-cap admission. The other outcomes are 35 adoptions with usage settlement, 36 quarantines and 23 retirements. These are scripted observations, without a guest or supervisor.

Only Store.units varies. The inline reference calls the service directly. All helpers read two unsigned little-endian 64-bit counters and return one unsigned 64-bit result for shadow-v1. Generated inputs remain within 10^10 CPU microseconds and 10^14 MiB microseconds including prior totals. The Python pipe isolates process cost. C++ would duplicate C's fixed-size arithmetic and pipe protocol without exercising a distinct design. Only C was needed for that comparison.

All 25 trials matched on every counter pair and result, ordered decisions, boxes, movements, budgets, journal, audit and outbox rows. The latter two remain empty at the chosen task cap. Comparison happens before emitting [raw results](results.json). Each helper also rejected truncated and out-of-range frames. A separate closed-pipe test kills the helper after a held reservation, injects EOF during settlement, verifies the reopened ledger is unchanged and retries once with inline Python. This tests ledger rollback and recovery in the harness. There is no automatic service failover. A separate C replay also passed with GCC -O1 -fsanitize=address,undefined -fno-sanitize-recover=all. This leaves the ADR 5 C ownership, fuzz, coverage, TSan and signed rollback requirements open.

## Measurements

One client, five repetitions in rotating order on WSL2 Linux CPUs 10 and 11. Each row reports medians across runs, including nearest-rank latency percentiles computed per trial. Throughput and latency exclude worker launch and three initial probes. CPU includes parent replay plus full child lifetime including launch, amortized across 96 steps. Parent VmHWM is cumulative for the shared harness. Worker VmHWM is separate, read before exit. Both report maxima in KiB. Short runs, shared machine noise and 96 observations per tail limit precision. The p99 is the slowest step.

|Mode|Steps/s|CPU us/step|p50 us|p95 us|p99 us|Ready ms|Parent KiB|Helper KiB|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|Inline|881|1135|1056|2096|2861|0.01|28244|0|
|Python pipe|768|1539|1139|2711|3045|46.50|28252|10160|
|Go|806|1296|984|2978|3372|2.19|28268|1996|
|Rust|805|1217|1137|2649|3407|1.50|28280|2240|
|C|848|1166|1019|2631|2949|1.13|28224|1560|

## Economics and decision limits

No helper delivered the [ADR 5](../../../docs/vander/architecture.md) 25% bottleneck gain. Even C's median p95 rose 25.5%, beyond 5% tolerated regression. CPU increased across the board. Per billion steps at an illustrative $0.05 per core-hour, incremental CPU cost was $5.61 for Python pipe, $2.25 Go, $1.14 Rust and $0.44 C at this process lifetime. These are scenario calculations, without measured production demand or a billing forecast.

Assume $100 per engineering hour. Allow 40 hours up front plus two hours per month for Python pipe or Go, 60 plus three for Rust and 80 plus four for C. These planning estimates cover wiring, packaging, process supervision and maintenance, before independent certification. Python pipe reuses the interpreter. Go adds a 2.15 MB CGO-disabled executable and target builds, Rust a 4.37 MB artifact and another toolchain, C a 16 KB executable and memory-safety review. Every helper adds ABI versioning, timeouts, monitoring and recovery ownership. Inline has no incremental cost.

With nonpositive measured savings there is no finite CPU payback at these rates. Even eliminating all 1,135 us of CPU would save only about $15.76 per billion steps. Recovering the lowest six-month spend of $5,200 would then require about 55 billion steps monthly. Reopen if representative profiles show a different bottleneck or a batched or in-process design changes this comparison. No conclusion about a whole-service rewrite follows. The full pinned-host 100,000-record replay at 1/16/64 concurrency, five repeats of upstream, profile-optimized Go, wrapper and isolated Rust with crash testing and measured demand remains outstanding for broader adoption.

## Reproduce

Use unprivileged little-endian x86-64 Linux, Python 3.11+, Go 1.26, Rust 2021 edition and GCC. From this directory with two available logical CPUs and a writable Linux temporary directory, run the following. Change affinity if required. The build and ledger files live in a temporary directory.

```sh
export CGO_ENABLED=0 GOMAXPROCS=2 GOENV=off GOPROXY=off GOTOOLCHAIN=local
taskset -c 10,11 python3 -B compare.py > results.json
python3 -B report.py
```

The report prints the table columns followed by modeled CPU savings in dollars per billion steps. Compiler versions, executable sizes, build times and individual step timings are in results.json. Go used an empty temporary build cache.
