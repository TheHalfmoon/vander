# Language decision · ADR 5

Retain Python for these service paths. No candidate clears all five gates. Keep these unprivileged prototypes outside runtime imports and packaging. Favor memory-safe implementations for future host work.

## Reproduce

On 64-bit Linux with Python 3.11+, Go 1.21+, rustc and GCC including ASan and UBSan, run from the repository root.

```sh
python3 -B native/compare.py > /tmp/vander-results.json
python3 -B native/report.py /tmp/vander-results.json
```

The [raw run](../../native/measurements.json) contains environment, versions, build measurements, worker samples, per-batch timings and nearest-rank p50/p95/p99. The [harness](../../native/compare.py) uses a cold temporary Go build cache and no third-party libraries. Linux WSL2, 12 logical CPUs available, repository on a Windows mount and native executables on temporary Linux storage. Python import costs reflect this placement. One run in fixed order, no isolation or confidence bounds. Do not extrapolate to a production host.

Each process receives four warmups and 128 measured pipe round trips of 128 records. The generator uses seed 321, all-zero, maximum, sequential and exact-budget vectors. A mismatch, unexpected trailing byte or process failure aborts the run. Zero failed batches out of 21,120 measured, excluding the extra sanitizer pass. Four clients run separate processes with a synchronized start. The shared Python driver, pipes and output verification contribute to wall time. There is no shared ledger contention here.

## Throughput and tail latency

Each cell shows aggregate batches/s and p99 round-trip microseconds. Multiply throughput by 128 for records/s. Below that, resource figures are per worker across trials. Ready time, full process CPU including imports and warmups, and final resident memory are medians. Peak is the largest pre-exit Linux VmHWM after exec. Build time and file bytes apply to unstripped executables. Python requires an installed interpreter and the service source.

|Kernel|Workers|Python|Specialized|Go|Rust|C|
|---|---:|---:|---:|---:|---:|---:|
|schedule|1|5336 / 376|7155 / 301|13455 / 169|16047 / 155|—|
|schedule|4|22170 / 497|17565 / 568|17376 / 616|16068 / 711|—|
|meter|1|9242 / 263|9770 / 249|17558 / 103|18718 / 146|17267 / 109|
|meter|4|16261 / 697|18502 / 526|20212 / 577|16599 / 698|21717 / 546|
|budget|1|5757 / 433|10484 / 177|14604 / 205|17719 / 125|—|
|budget|4|14249 / 644|17348 / 595|18782 / 693|20948 / 575|—|
|lifecycle|1|5602 / 335|7443 / 388|11799 / 156|12849 / 186|—|
|lifecycle|4|15121 / 569|16880 / 640|16761 / 683|14915 / 764|—|
|ingest|1|6901 / 560|9036 / 321|10365 / 169|9290 / 299|—|
|ingest|4|20405 / 515|15346 / 763|15287 / 836|19744 / 583|—|
|request|1|3018 / 3505|8238 / 206|10206 / 201|11019 / 153|—|
|request|4|18013 / 529|13321 / 1348|15983 / 801|13984 / 856|—|
|stream|1|2328 / 907|5990 / 337|8345 / 214|8699 / 291|—|
|stream|4|7249 / 1085|16302 / 968|14974 / 807|14454 / 734|—|
|supervise|1|6006 / 324|7950 / 237|9741 / 227|12291 / 158|—|
|supervise|4|16631 / 628|18922 / 599|15022 / 892|17399 / 751|—|

|Mode|Ready ms|CPU ms|RSS KiB|Peak KiB|Build s|Bytes|
|---|---:|---:|---:|---:|---:|---:|
|current|246.29|152.25|24278|24492|—|—|
|fast|249.75|142.87|24296|24424|—|—|
|go|2.62|8.49|2998|3372|6.368|2434841|
|rust|1.92|5.47|2250|2264|0.810|4378912|
|c|1.62|5.75|1752|1752|0.148|16304|

## Scope and adoption gates

The [Python reference](../../native/worker.py) calls fair_order for per-tenant FIFO round robin, Store.units for default CPU and RAM pricing, outcome for job status, box_view for revision projection and reconcile for zero, one or two observed instances. Streaming uses the service's JSON SSE encoding on integer sequence frames. Budget exercises the Store.adjust capacity predicate over eight decreasing caps with equal debits. Usage ingestion is a synthetic four-slot sequence high-water mark. These last two omit durability. Specialized Python exploits restricted inputs including fixed tariffs, ordered caps and numeric frames. Go and Rust produce the same projected outputs. The harness exercises concurrent revision projections through independent workers, without HTTP, locks, authentication or database I/O. Supervision covers the adoption decision only, without process control.

* **25% bottleneck gain.** Four-worker numeric streaming rose from 7,249 batches/s to 16,302 in specialized Python and 14,454 in Rust. This establishes a local optimization opportunity. Full frames contain arbitrary escaped text and other fields. No service bottleneck has been attributed to this restricted encoder.
* **At most 5% regression.** Rust scheduling at four workers fell from 22,170 to 16,068 batches/s. Go ingestion p99 rose from 515 to 836 µs. The single-worker request baseline also exhibits a large outlier. Repeat with isolated hosts before making capacity decisions.
* **Parity and budget.** Byte parity applies only to this generated domain. No replay, crash recovery, concurrent debit, configurable tariff, arbitrary JSON, identity fencing or durable transaction equivalence follows. The existing ledger remains authoritative.
* **Payback under six months.** Illustrative $0.04/core-hour, one fully utilized core per worker, four workers and 100 million numeric frames/month imply $0.00479 Python versus $0.00213 specialized Python in busy-time allocation (frames × 4 × price / 128 / batches per second / 3600). This excludes idle time, driver, storage and network. Even eliminating a dedicated always-on core at that rate saves only $175.20 over six 730-hour months. A hypothetical 40 hours at $75/hour needs over $500/month savings. Neither real prices nor qualifying demand are established. No paid resources were used.

Python preserves the current deployment and shared schema. Specialized routines duplicate invariants. Go adds a compiler and garbage-collected runtime but permits a single CGO-free binary. Safe Rust adds target builds and ownership review without a collector. Either separate process needs a versioned protocol, monitoring and failure handling. C was limited to a single arithmetic kernel. Its caller owns the pipes and the worker owns a stack buffer of 128 unsigned charges, bounded to 908,288,000 per record. ASan and UBSan exercised the valid corpus and rejected empty, truncated, invalid, NUL, wrong-kind and oversized requests. No C++ implementation was timed. C incurs extra memory-safety review and libc packaging. No native binary is installed or launched by Vander. Rollback is to discard the optional workers and rerun the Python service unchanged.

## Authority by component

ADR 1 and ADR 5 in docs/vander/architecture.md remain the proposed production runtime and rewrite gates. Go is the proposed control and host baseline. The shipped simulator and trusted developer service use Python. Keep that implementation as their reference. TypeScript remains the second client and Go is also used for black-box acceptance. No privileged runtime language has qualified. Before replacing any incumbent run the original 100,000 seeded records at concurrency 1, 16 and 64, five repetitions each against unchanged upstream, optimized Go, wrapper and isolated Rust on identical hosts, including durable parity and crash recovery. The kernel experiment cannot waive that gate.
