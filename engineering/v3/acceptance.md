# Acceptance ledger · 1 January 2027

## Superseding KVM evidence

[Ubuntu development qualification](wsl.md) adds 28 distinct passing cases to the earlier 188 executions. The resulting **216 passed, 186 distinct, 0 failed, 0 skipped** total counts the earlier selection and the new Linux cases at 2d7b2dd separately. It excludes individual microVM experiments and reviewer duplicates. The earlier package digest below belongs to the earlier control-plane implementation. The refreshed package includes updated hardware documentation and root manifest. Its digest belongs in the GitHub PR receipt. Run the lab commands in the linked guide only from the full repository.

## Original control-plane checkpoint

Implementation [36e5d16cb960e8e892c6ac3d9cd3a42e27cf9c8c](https://github.com/TheHalfmoon/vander/commit/36e5d16cb960e8e892c6ac3d9cd3a42e27cf9c8c). Clean branch checkout, 199 paths. Two independent clones. Extra verification scripts and results after freeze are outside the release package.

## Counted release selection before KVM access changed

|Selection|Passed|Boundary|
|---|---:|---|
|W00|8|Planning only, nested executions excluded|
|Signed release|3|Bootstrap, lifecycle and adjacent migration|
|Windows component suite|99|Includes 12 control cases, offline federation, policy and five release tests|
|Python SDK|9|Discovery under clients|
|Node|7|5 SDK and 2 viewer tests|
|Ubuntu|28|Runtime coordinator, Firecracker protocol, worker and measured Linux|
|Go|4|TestOperation, TestCap in two packages, TestJourney|
|PostgreSQL repeats|30|12 base and 6 measured under each of three connection policies|
|Total|188|158 distinct, 0 failed, 0 skipped in this OS-specific selection|

V2 reproduced 139/139 before implementation. Excluded from both totals are nested replays, diagnostics, browser scripts, performance samples, platform rejection, negative controls and reviewers' duplicate runs. The independent installed copy passed 39 Windows tests and 6 Ubuntu measured tests. A separate exploratory attempt of those Linux-only cases on Windows failed 3 of 6. One earlier Windows peer-credential check skipped and ran on Linux. The first PostgreSQL view DDL failed and was corrected. The temporary WSL Go toolchain disappeared during one transition. Re-extracted the Ubuntu packages locally and reran all four Go cases uncached. No hardware measurements were attempted.

## Replay

Use the [V2 environment and commands](../resume.md) on a clean checkout, replacing its component and Linux unittest lines with the expanded selections below. Run in a trusted disposable test environment, no customer DSNs or owner variables. Use Python -B. Windows CPython 3.14.7, Edge, Playwright, Node 24 and cryptography 50.0.1. Ubuntu CPython 3.14.4, bubblewrap, PostgreSQL 18.7, pg_virtualenv, Go 1.26.8 and Node 24.15.0. Set the Linux import path to the approved drivers. The pure Python wheel SHA-256 pins are psycopg 3.3.3 per V2, psycopg_pool 3.3.4 be97c68ac0bf7c9eb95cd9640a5844e0eff3c5151df8805894d8873f30a8cecd and typing_extensions 4.16.0 481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8.

```sh
python -X utf8 -B engineering/v3/check.py
python -B research/replay.py
python -B distribution/test_cell.py
python -B engineering/v3/offline.py
node --test interactive/session.test.ts
python -B -m unittest control.test_service control.test_operator edge.test_policy enterprise.test_bridge runtime.test_runtime supply.origin_test builds.test_policy interactive.test_session economics.test_optimize distribution.test_release migration.test_adapter commercial.test_adapter snapshots.test_store control.test_team byoc.test_operator commercial.test_handoff
# Ubuntu
python3 -B -m unittest runtime.test_coordinator runtime.test_firecracker runner.test_worker control.test_measured
VANDER_POOL_TEST=1 sh control/pg_measure.sh
python3 -B engineering/v3/mutation.py
sh engineering/v3/go-check.sh
sh engineering/v3/journey.sh
pg_virtualenv -t -v 18 python3 -B -m control.contention
```

With a trusted archive of PR 3 at ef1b262 in a sibling directory named baseline, run `python -B engineering/v3/adjacent.py ../baseline`. Direct V2 Service creation, one nonzero command, drain, bad digest rejection, copy migration, exact journal comparison and credential revocation passed. No privilege or original movement history was invented. Test scripts use temporary credentials. The separate [offline check](offline.py) accepts a current signature and rejects expired, future, foreign issuer and missing public key inputs. Independent archive contained 162 entries, SHA-256 888ebbe8eeee86b02dbcdfdd448c2e4d5d95d7f37de55648f039ffd46bae13e7.

Edge journeys passed English and RTL Arabic layouts including narrow widths, access restrictions, files, command, alerts, receipt and revocation. Local controlled-page tests covered capture, playback, input gating and disconnect purge. Python and TypeScript client replays passed, including Linux cross-platform console/TypeScript. Go observed first simulator output at 33.07 and 106.28 ms respectively, one sample per language. The 24 µUSD SDK fixture is versioned separately from planning examples. Cursor expiry here is injected.

## Performance and finance

Six clients each attempted 60 cycles of create, replay, terminate, balance. 360 successful cycles per policy with zero held at each end. [Initial run](pg.json) at the first locking change, [repeat](pg-final.json) after ledger corrections. Second run using cd8f77c control logic, unchanged in the reviewed controller. Fixed order, one machine, no external load guarantee. Each database was new. RSS is process high-water across runs. CPU excludes PostgreSQL. Illustrative client/controller allocation at $0.04/core-hour equals process CPU seconds × 40,000 / 3,600 / successes in µUSD.

|Policy|Initial → repeat cycles/s|Repeat p50/95/99 ms|CPU s|KiB RSS|DB bytes|µUSD/cycle|
|---|---|---|---:|---:|---:|---:|
|New connection|6.03 → 6.49|910 / 1103 / 1203|83.12|40744|10368703|2.566|
|Serialized reuse|22.09 → 24.28|226 / 379 / 399|7.89|40744|10286783|0.243|
|Bounded pool|6.89 → 7.01|853 / 1013 / 1102|72.14|42792|10568207|2.227|

Keep reuse opt-in for this local workload. The pool permits independent task progress under an explicitly held lock. Six measured operations across two services settled once. Eight tasks sharing one organization admitted one hold. Separate planning race on PG18 admitted 10 of 64 requests with 16 clients. Twenty settlement attempts charged 100 and absorbed 30. All six fixture scopes released. Eight denied privilege statements per login profile. Reconnect after closing the client passed. No database partition or multi-day endurance proof.

[100 isolated process launches](process.json) gave 27.694 / 46.875 / 60.488 ms, 220 child CPU ms and 28,464 KiB cumulative child peak, zero failures. These use a fixed Linux quickstart. No inference about cold VM, warm VM, restore, desktop, safe customer density or sub-1% meter error. [Native kernels](language-decision.md) remain separate.

**Finance decision · Astra, engineering owner · STOP sales.** Prioritize self-hosted teams operating their own infrastructure. At $199 and one support hour the license models 55.82% contribution. BYOC $299 gives 37.48% at two hours and −36.10% at six. Physical best is 23.79%, below 30%. No realized margin improvement claimed. [Cost model](../../docs/vander/results.md) reproduces $0.356 compute, $0.358424 per success with wake/storage, $0.714424 at one full retry per success, $181,422 modeled pilot-full 90-day cash and −$39.70245 monthly contribution. No paid validation. Withdraw any quote on drift. Require reviewed rate context, actual support, successful workloads and separately approved demand before reopening. This engineering decision does not supply a finance signatory or satisfy R063.
