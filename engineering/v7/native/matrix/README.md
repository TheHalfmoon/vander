# R031 · Batched lifecycle and usage matrix

[Replay](replay.py) uses the existing [workers](../../../../native/) unchanged for measurement. Seed 321 generates 1,000 alternating batches of 100 values from 0 through 15. Each trial processes exactly 50,000 lifecycle state projections and 50,000 usage high-water updates. The four usage slots reset per batch. The [SQLite study](../README.md) covers actual ledger changes separately.

Each concurrency uses one persistent process per client, four excluded warmup batches per worker and five rotations through the five modes. The current worker calls service Python, fast uses its specialized Python process path, go disables PGO, pgo uses a Go CPU profile and rust runs the optimized worker. A temporary training build adds profiling hooks and replays seed 322 250 times. [Raw results](results.json) include training evidence, compiler versions, sizes, affinity, input and reference SHA-256 and all trial summaries. No trained executable is shipped.

Each client gets a contiguous ordered slice. Every response line must match the current Python reference byte for byte at its assigned position, followed by a clean exit with no extra bytes. No global completion order across clients is required. This checks the process protocol against a shared reference, without independent proof of its semantics.

The table shows medians of five trials. Throughput counts millions of records per second across all clients, from earliest start through last response. Nearest-rank p95 and p99 measure a verified 100-record pipe round trip in microseconds including Python client scheduling. RSS sums post-workload process readings, counting shared pages repeatedly. CPU includes worker startup, warmups and shutdown per measured record, excluding the common driver. The final column models USD per billion records at $0.05 per core-hour.

|Clients|Worker|M/s|p95 us|p99 us|RSS MiB|CPU us|USD/B|
|---:|---|---:|---:|---:|---:|---:|---:|
|1|current|1.00|177|211|24.0|1.735|0.0241|
|1|fast|1.27|115|160|24.0|1.437|0.0200|
|1|go|1.94|80|104|6.3|0.258|0.0036|
|1|pgo|2.01|71|97|6.3|0.254|0.0035|
|1|rust|2.05|59|88|2.2|0.250|0.0035|
|16|current|1.39|2380|3292|384.8|25.276|0.3510|
|16|fast|1.43|2346|3026|384.5|24.331|0.3379|
|16|go|1.38|2626|3760|38.4|1.312|0.0182|
|16|pgo|1.39|2683|3755|38.6|1.310|0.0182|
|16|rust|1.46|2193|3084|35.2|0.396|0.0055|
|64|current|1.45|8719|11841|1539.2|94.432|1.3116|
|64|fast|1.43|8662|11862|1537.6|92.019|1.2780|
|64|go|1.39|10401|15077|138.1|2.204|0.0306|
|64|pgo|1.37|10983|14874|138.7|2.295|0.0319|
|64|rust|1.52|8299|11700|140.6|0.772|0.0107|

All 75 trials verified 515,723 output bytes apiece across 7.5 million measured records in total. Rust delivered 2.05 times current throughput with one client but gained about 5% at 16 and 64. Go PGO did not add 25% over ordinary Go at any concurrency. Go p99 exceeded current by more than 5% at both higher levels. The shared Python driver and ten available logical CPUs limit interpretation of high concurrency. The 64-worker case amortizes a fresh interpreter over only 15 or 16 measured batches each, making its CPU cost unusually startup-sensitive.

Keep the existing service. At the [earlier assumptions](../README.md), six months of Rust adoption and maintenance would cost $7,800. Saving the modeled $1.30 per billion records at 64 clients would require about one trillion records each month to break even in six months. At one client the corresponding demand is roughly 63 trillion per month. Doubling the core-hour price halves those thresholds. No demand or sustained CPU bottleneck at this scale was established. Native workers would still require packaging, supervision and operational ownership.

This completes the requested counts for two existing stateless batch kernels. The upstream reference here is Vander's current Python worker. The fast process specializes its logic. There is no production upstream runtime, durable crash replay, integrated budget or customer workload in this matrix. This does not clear the full ADR 5 deployment gate. For separate SQLite cap, rollback and helper-loss tests see the [ledger comparison](../README.md).

Run on Linux with Go 1.26, rustc, Python 3.11+, taskset and writable temporary storage. Use the same logical CPUs where available. Go runtime parallelism is set to one per process. Staging copies worker sources and Python imports to a temporary Linux directory.

```sh
cd engineering/v7/native/matrix
timeout 300 taskset -c 2-11 python3 -B replay.py > results.json
python3 -B report.py
```
