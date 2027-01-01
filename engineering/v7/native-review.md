# R031 independent review of 02a93f1

Keep pricing inline. This is a supported decision for the SQLite simulator at the tested process lifetime. Keep the broader ADR 5 adoption gate open.

I read the V7 R031 requirements and closure rows, docs/vander/architecture.md ADR 5, the committed runner and all four helpers. I used a separate archive of 02a93f1. The SHA-256 of native/measurements.json matches the recorded source. The prior census has 165 workers with 128 timed batches each, all trials reporting zero errors. Meter contributes 3,200 batches and the seven other paths contribute 2,560 each, totaling 21,120. The cited single and four-worker meter rates match the source to rounding. These counts describe earlier microbenchmarks.

I replayed the inline fixture once on Windows with Linux-only resource counters stubbed. The ordered values, decisions and SQLite snapshots reproduced digest 289e04fc91bd9150a4268842eb050f7e8b7222edcc6750b12d3dc0288106b396. There were 68 timed pricing calls, 35 adoptions, 36 quarantines, 23 retirements and two denials. The ledger contained 116 movements and 35 journal rows. Audit and outbox were empty. All four helper formulas match the bounded default tariff. The runner rejects any difference before printing results. Only the shared digest is stored, so historical parity rests on that check. I did not rebuild the workers or repeat fault and sanitizer runs. The EOF test exercises a held reservation with a pre-killed helper and manual inline recovery.

I independently sorted 2,400 raw timings from five repetitions of each mode. Every trial matched nearest ranks 48, 92 and 96. The published medians, startup, peak memory and CPU figures agree. Throughput uses the recorded rate, whose implied wall time was within 5% above the summed step times. The raw file omits a separate elapsed duration.

|Mode|Steps/s|CPU µs/step|p50 / p95 / p99 µs|p95 change|Extra USD/billion|
|---|---:|---:|---|---:|---:|
|Inline|881.36|1134.71|1056 / 2096 / 2861|–|0|
|Python pipe|767.81|1538.84|1139 / 2711 / 3045|+29.3%|5.61|
|Go|805.51|1296.45|984 / 2978 / 3372|+42.0%|2.25|
|Rust|804.86|1216.85|1137 / 2649 / 3407|+26.4%|1.14|
|C|848.32|1166.16|1019 / 2631 / 2949|+25.5%|0.44|

No candidate meets 25% improvement and ≤5% regression. At $0.05/core-hour divide the CPU delta in µs by 72 for added dollars per billion steps. No finite CPU payback follows. Even zero CPU saves only $15.76/billion, requiring 54.99 billion monthly steps just to break even in six months at the assumed $5,200 minimum spend. Demand and engineering costs are assumptions. CPU includes child startup, so a longer process lifetime could change the comparison.

The V7 comparison supports deferral for this boundary. It does not establish full ADR 5 coverage. The 100,000-record 1/16/64 matrix with the specified upstream and optimized variants, operational crash recovery and measured demand requires separate evidence. No new C or kernel component is justified.

## Follow-up at f99353c

I checked the matrix from a separate archive. All 75 trials match the planned mode rotations at 1, 16 and 64 clients. Each recorded 1,000 verified batches. The contiguous client partitions cover every index exactly once. I independently generated the seed 321 input and derived each usage value from its slot maximum over the batch prefix, with lifecycle labels from the three-state mapping. Both SHA-256 digests match, including 515,723 reference bytes per trial. The Python, Go and Rust code implements those mappings. The runner compares each response line in client order, checks for extra bytes and requires a successful exit. Stored summaries omit actual response streams and individual timings, so I verified the reference, source checks and trial aggregates without repeating the native runs or independently reconstructing within-trial percentiles.

All 75 rates agree with 100,000 records divided by elapsed time. All 15 table rows match the trial medians, including CPU, RSS, p95, p99 and modeled cost. One prose rounding correction is warranted. Dividing unrounded single-client median rates gives 2.0611× for Rust over current, which rounds to 2.06×. At 16 and 64 clients gains are 4.88% and 5.21%. Go p99 regresses 14.2% and 27.3%. Go PGO throughput changes by +3.4%, +0.9% and −1.0% against Go.

At $0.05 per core-hour the Rust CPU savings are $0.02062, $0.34555 and $1.30083 per billion records. The $7,800 six-month spend requires 63.04, 3.76 and 0.999 trillion records per month respectively to break even. Strictly shorter payback requires more volume. Doubling CPU price halves these thresholds. Doubling the combined adoption and maintenance spend doubles them. Worker startup counts toward CPU while driver CPU is excluded. Sustained savings cannot be inferred for long-lived workers.

This supplies the ADR 5 trial counts for the two kernels only. No representative demand, full production runtime replay or durable crash recovery was demonstrated by the matrix. Keep the current implementation.
