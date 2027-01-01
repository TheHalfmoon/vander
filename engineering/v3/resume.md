# Vander V3 · founder checkpoint

[PR 4](https://github.com/TheHalfmoon/vander/pull/4) stacks on PR 3 ef1b262, PR 2 and PR 1. Keep history intact. Latest reviewed development implementation [2d7b2ddc72014ef39f098cc1bf3b23b4765e1e19](https://github.com/TheHalfmoon/vander/commit/2d7b2ddc72014ef39f098cc1bf3b23b4765e1e19). [Real KVM boot, memory restore, guest challenges and shadow invoice](wsl.md) passed for a fixed trusted guest. Production admission remains closed. Earlier control-plane implementation [36e5d16cb960e8e892c6ac3d9cd3a42e27cf9c8c](https://github.com/TheHalfmoon/vander/commit/36e5d16cb960e8e892c6ac3d9cd3a42e27cf9c8c). Subsequent evidence and test helpers are outside the installed bundle. Resolve the delivery with git rev-parse HEAD.

**Decision** — continue private synthetic development only. All eleven gates HOLD individually. Engineering has 30 unfinished groups. Functional coverage lacks a complete isolated journey. Runtime lacks a provisioned guardian. Security lacks independent isolation evidence. Performance lacks VM cohorts. Economics lacks paid demand. Self-hosted lacks disconnected recovery. BYOC lacks a qualified provider. Enterprise lacks live federation lifecycle. Pilot lacks W17. Commercial launch lacks payment, support and regional approval.

|Measure|Round 1|Round 2|Round 3|
|---|---|---|---|
|Original verified / partial / blocked or deferred|20 / 41 / 10|20 / 41 / 10|35 / 28 / 8|
|Engineering / external still open|45 / 6 retrospectively|45 / 6|30 / 6|
|Accepted original orders|1|1|1, W00 only|
|Additional local requirements tracked separately|0|10|10 carried forward|
|Test executions / distinct|87 / 79|139 / 117|216 / 186|
|Execution|Simulation and namespace fixture|Trusted Linux, measured queue and SSE|Configurable worker group, scoped PostgreSQL, bounded pool, outbox leases, refund allocation, signed local installer|
|Guest qualification|None|None|Trusted WSL fixture only. No production certification|

The 15 promotions are R011–021 source research, R026 design protocol, R043 persona outcomes, R047 sequencing and R057 public rate analysis. No production acceptance follows. R040 and R041 move from deferred to partial for the offline edge. Six external and two engineering deferrals remain among eight blocked rows. [Requirements](requirements.csv) and [orders](work-orders.csv) preserve the original boundaries. [Review](review.md) records the independent findings.

## Resume from GitHub

1. Clone the PR 4 head with core.autocrlf=false. Check GitHub for later work. Use [acceptance](acceptance.md) and [V2 prerequisites](../resume.md), then run python -B engineering/v3/check.py. Never run the disposable tests on shared infrastructure.
2. Follow the [offline installer](../../distribution/README.md). Keep the API on loopback. Use the [trusted workload guide](../v2.md) for Linux. The selected limits are 1–8 workers, one to three slots per worker, 1–30 seconds maximum policy and 60–86400 seconds for completed operation frames in Linux development. Request and template limits still apply. Defaults remain 1, 2, 3 and 3600. Coordinate identical settings across instances. Use --reuse-postgres for serialized connection reuse or --pool-size 2 through 24 for independent transactions. Neither enables real VM dispatch.
3. Start with the first [open recovery test](blockers.md) in control/test_measured.py, jobs.reconcile and jobs.execute. Add an evidence-consuming transition before allowing any hold release. Repeat the three PostgreSQL policies, named Go checks and SHA-specific independent review. Preserve the last working DB and runner until negative tests pass.

[Reuse and rights](source-reuse.md) · [Native decision](language-decision.md) · [Raw native data](../../native/measurements.json) · [Hardware](../../supply/hardware.md) · [Economics](../../economics/README.md) · [Full prior evidence](../resume.md)
