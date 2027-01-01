# Independent implementation readiness review

## R023 · C · 89ad0ae0c756a5e87b5cca07768859c1d3cca16c

**Major** — engineering/v7/provenance.md lines 7–10, supply/inventory.py lines 215–228, source and rights coverage. The lock graph includes possible dependencies. The exact linked Firecracker components, musl revision, linked static members and seven packages with unresolved notice coverage still require evidence. Capture link/build records for the pinned distribution, reconcile each component to the source and applicable terms, authenticate kernel source descriptors and add coverage assertions. Keep redistribution on hold.

All 14 trusted ORIGINS digests matched the exact Git blobs. The graph test passed with 268 packages and 589 relationships, including the distinct module sets for the three guest profiles. Four supply.test_provenance tests passed locally, including manifest and fixture mutations. Windows skipped symlink creation. The first p23.log records 15 passing tests and signed guest activity. No final rerun, VM run or independent binary rebuild is claimed here.

## R024 · C · 349c8cf166bd33d9f97785f7c77c8b76662112f1

**Major** — distribution/upgrade.py lines 49–55, 93–94 and 148–157, failure reporting. In a temporary home with cell.json containing {}, mock install, use a no-op signature callback and set os.fsync side_effect to [None, OSError("single write failure"), None]. The target report leaves migration.json.next. The exception handler opens the same path exclusively and raises FileExistsError with the home path. The saved report says source/running. The first and final writes also fall outside the handler. Clean up the writer's own temporary file on failure, guard reporting failures with sanitized diagnostics and distinguish an already published generation from an aborted attempt. Inject single and persistent failures at source, target and completion. Assert the selected database, redacted CLI error and next locked recovery outcome.

Offline recovery mutations with a truncated pending report correctly resolved both recovered-aborted and recovered-committed using the selected generation. Inspection of distribution/test_upgrade.py confirms populated rollback, previous-reader restore and interruption probes. I did not run the full canary or heavy tests during benchmarking. No repository edits.
