# Cost sensitivity and timing at 3e515666f63af4190d6528424002cdfa91fa6da2

Run `python -B engineering/v6/current.py` to check all six source hashes per cohort and recalculate. From a private native Linux archive of the implementation with the same pinned assets, run `python3 -B engineering/v6/bench.py /absolute/asset/path MODE N`. Use the following order. N is four except parallel, which uses two pairs. Other test and compilation processes shared this WSL2 host. These results cannot isolate a code change or forecast production capacity.

|Mode|SDK ready p50 / p95 ms|VMM CPU p50 / p95 ms|Controller plus SDK peak KiB|
|---|---:|---:|---:|
|[Unprepared](current-unprepared.json) (third)|3348.9 / 3647.0|1232.2 / 2202.3|37384|
|[Prepared](current-prepared.json) (first)|1078.1 / 1507.8|933.1 / 1395.6|37700|
|[Staged](current-staged.json) (second)|637.5 / 1803.7|962.2 / 1980.0|37976|
|[Reserved lookup](current-warm.json) (fourth)|3.1 / 4.4|759.0 / 2187.9|38228|
|[Parallel](current-parallel.json) (fifth)|883.1 / 973.3|511.5 / 624.7|39264|

20 successful guest tasks. The 16 serial restores had p50 410.9 ms and p95 569.5 ms. Fifteen were below 500 ms. Nearest-rank p95 equals the maximum here. Peak VM cgroup usage reached 362296 KiB. See [the earlier 52-task experiment](performance.md) separately. Its hashes predate the final controller and clients. Existing reserved lookup excludes provisioning.

Across this mixed sample, 176 shadow microdollars divided by 23.648746 VMM CPU seconds implies a ceiling of $0.026792 per busy core-hour before RAM, idle capacity, orchestration, storage, network, failed jobs, support or payment fees. This ceiling assumes all shadow units could be collected. No cash was collected. At a hypothetical $0.03/core-hour the CPU alone would cost about 197 microdollars. Do not quote a hosted rate from this sample.

The [subscription model](../../economics/README.md) gives 55.82% contribution at $199 self-hosted with one support hour, and 37.48% at $299 BYOC with two. Six hours takes BYOC to −36.10%. Linear interpolation places break-even near four hours, before additional unmodeled costs. Track support per account, separate failed-run cost and measure utilization before offering either plan. No verified paid demand.
