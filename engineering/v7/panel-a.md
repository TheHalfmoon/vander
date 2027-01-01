# Independent EGM review · panels 01–04, 16 and 18

Reviewed 7bff042fadac9bf341ab1d21c012a46701378787 on Windows. Decision **HOLD** for product completion, RC1, production and commercial launch. This is an independent engineering review with no Google involvement. Counts below describe the pinned register. They do not renew every historical acceptance.

## 01–03 · Traceability passes, closure remains partial

I ran `python -B engineering/v7/check.py` and `python -B docs/vander/verify.py`. Both passed. The latter verified the planning manifest, two client replays and eight tests. I grouped each CSV separately and excluded the ten V2 extensions from the 71.

|Scope|A accepted|B pending qualification|C partial|F external|
|---|---:|---:|---:|---:|
|30 engineering|2|6|22|0|
|71 original|37|6|22|6|
|20 orders|1|1|18|0|

No D or E. R028 and R031 have scoped A decisions. R024, R027, R029, R030, R033 and R069 carry B. W00 inherits planning acceptance. W03 carries B. I changed R028 to C with failed tests in memory only and called engineering/v7/check.py registers(). It rejected the change with “W03 prerequisites open” at line 265. The checker validates relationships and historical links. Separate panel results take precedence for substantive defects. Acceptance of all 30 and all 20 is denied.

## 04 · Source reuse and architecture

The E2B Go port in runtime/upstream_memory.py lines 1–17 identifies the revision and modifications. lab/cell.py imports placement, control/microvm.py lines 353 and 376 consume admission logic, and distribution/manage.py lines 43 and 60 include code and license. The native matrix reuses workers for comparison. Its README separates protocol equivalence from semantic proof. No native replacement is claimed.

**High · R023 / W01 · HOLD redistribution.** supply/provenance.py and engineering/v7/provenance.md document local artifact checks with unresolved exact linked dependencies, musl version and source association. Digest matching alone cannot establish redistribution rights or reproducibility. Capture authenticated source and link records, compare the resulting inventory to packaged notices and rerun clean builds with omitted, altered and additional member controls. Independent rights review remains necessary.

## 16 · Performance and economics

I ran `python -B -m unittest -v economics.test_optimize runtime.upstream_memory_test`. Twelve passed, one Linux Firecracker admission case skipped. All six economics cases passed. The USD 199 self-hosted 55.82% and USD 299 managed 37.48% at two support hours depend on assumed costs. Managed falls to −36.10% at six hours. Retain self-hosted priority.

**High · R065 / W17 · HOLD performance qualification.** I reran `python -B engineering/v7/performance.py`. Its historical source checks and calculations reproduced 58/70 restores below 500 ms with p95 585.10 ms and 13/15 with p95 513.96 ms for the separate guardian cohort. The latter peaked at 361856 KiB and spent 14.636672 VMM CPU seconds for 108 shadow microdollars. The CPU-only ceiling is USD 0.026563 per busy core-hour. Neither cohort measures this HEAD or collected revenue. Retest identical paired workloads on the current implementation, include preparation, failure, idle and supervisor costs, and repeat on qualified physical hosts with independent accounting before making a latency or margin commitment.

## 18 · Product completeness and continuation

**High · R032 / W05 · HOLD integrated grants.** control/__main__.py lines 237–240 restrict renewable grants to SQLite simulation or linux-dev. Firecracker and PostgreSQL cannot use that path. Retain the rejection while implementing transactional renewal, worker fencing and idempotent dispatch. Retest duplicate renewals, expiry during a running command, lost acknowledgements and crash recovery against the same budget on both backends.

**High · R045, R049, R050 / W09, W11 · HOLD RC1 journey.** distribution/accept_vm.py lines 87–97 start a separate systemd scope and guest_check before the workload client. The terminal field at line 223 contains sandbox counts. The test cannot establish interactive control of the same running task. Bind attach and consent to the active guest, enforce revocation on reconnect, then repeat the installed journey with input, resize, interruption, revoked reconnect, cleanup and receipt verification. See engineering/v7/self-hosted.md step 17.

Section 21 remains open. The grant and same-guest integration work can progress independently of commercial authorization. This review ran no new VMs, physical qualification, paid trials or installation. Historical performance recalculation and planning replay do not substitute for those gates.
