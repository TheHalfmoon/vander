# Independent integration review, panels 11–15 and 17

Reviewed delivery at 7bff042fadac9bf341ab1d21c012a46701378787. HEAD matched before and after. Findings concern acceptance scope. Decision is HOLD for full product and RC1. Local passes below apply to their exercised paths only.

## Independent runs

- Windows Edge on disposable loopback sessions passed both python -B web/check_terminal.py and python -B web/check_overview.py. The first used the WSL Linux development worker at 360 pixels. It exercised an interrupted stream, replay without duplicate output, resize, two calculations, quit, Arabic cancellation and timeout, simulated 410 and release of the hold. The second used the VM UI fixture.
- WSL Python unittest ran distribution.test_{cell,upgrade,release,deletion}, enterprise.test_{bridge,oidc,provider}, byoc.test_{provider,operator}, migration.test_{adapter,sdk,sdk_live}. 55 passed and the asset-dependent KVM case skipped. Two additional loader errors in the initial invocation came from naming clients tests as package modules. Running python3 -B -m unittest discover -s clients resolved both imports and all 23 passed.
- Node tests for clients/sdk.test.ts, clients/terminal.test.ts and interactive/session.test.ts passed 14/14. No independent VM, real provider, external tenant, production signing or PostgreSQL run by this reviewer.

## 11 · Major · R049/R050 and §13E · HOLD

interactive/live.py (offline browser context) and interactive/guest.py (Session with fixed lab owner and epoch recovery) serve separate controlled surfaces. interactive/guest_check.py verifies changed PNG, playback, revocation, recovery under a fresh grant and worker exit. The Node gate tests passed. This does not establish task-scoped takeover of a customer's existing guest. Bind the session to authenticated task and guest identities, preserve revocation across recovery, then test two distinct tenants, disconnect, worker restart, stale grant denial and replay against that same guest.

## 12 · Major · R045/R071 · HOLD provider compatibility

migration/sdk_live.py journey compares exact expected calls over subprocess pipes. guest_result invokes Vander's own Client. cancellation explicitly leaves work unclaimed. Local E2B Python 2.68.1 and Daytona API v0.190.0 tests passed create, delete, receipt, unsupported action and 401. Native retry and terminal tests passed. Provider callers still lack demonstrated file, running-command and cancellation equivalence. Implement those provider transports and rerun the pinned clients through upload, observation before exit, interrupted stream, in-flight cancel, duplicate request, teardown and final receipt.

## 13 · Blocker · R055/R056 and §14 steps 10, 17, 22–24 · HOLD RC1

distribution/accept_vm.py serve runs interactive.guest_check separately from the task. web/app.js configureLive gates terminal access on linux-dev. distribution/deletion.py _redact replaces a revoked credential digest. The recovery tests prove this limited deletion survives restore. The journey cannot certify live interaction with the task VM, incremental output during work or recovery of all deletion classes. Connect the installed task to a guest interaction path, check first output before completion, enumerate supported deletions and enforce them on restore. Repeat from a populated pre-deletion backup and verify surviving rows and a new task.

## 14 · Major · R029/R055/R056 and §13H · HOLD

byoc/provider.py EC2 and OpenStack read disconnected exports. OfflineOperator validates signatures and plans using SignedInventory from enterprise/provider.py. enterprise/test_oidc.py exercises a synthetic provider. Offline trust, identity, rotation and denial tests passed. These runs cannot certify private deployment, live SSO or fleet recovery. Bind the plan to a customer-controlled deployment adapter and tenant identity. Retest provisioning, drift, membership withdrawal, private network boundaries, rollback and restore in an authorized isolated account.

## 15 · Major · §13I · HOLD full experience

web/index.html provides task receipts, operations and terminal controls. web/app.js configureLive handles capability denial. The Edge runs passed English and Arabic flows including RTL and width checks. The console has no integrated browser or desktop entry for the selected sandbox. Operators cannot complete those workflows from the dashboard. Surface capability-aware session controls and clear unavailable states. Repeat keyboard-only navigation, screen reader announcements, RTL focus order, consent, expiry and reconnect on narrow and wide displays with a real guest.

## 17 · Blocker · §14 fresh independent acceptance and steps 26–28 · HOLD

distribution/test_cell.py test_lifecycle passed signed guided setup in temporary storage, health, restore with owner rotation, rollback and removal. distribution/test_upgrade.py covered an actual prior package in local SQLite tests. distribution/accept_vm.py exercise copies bootstrap files from the checkout even with --package, signs locally and synthesizes the VM predecessor by editing web/style.css. A private extraction on a prepared host cannot prove independent reproducibility or real VM version transition. Supply a separately authenticated bootstrap and asset set with two genuine signed generations. On a clean compatible Linux host with the original checkout unavailable, execute all 28 steps, interrupt upgrade, verify rollback, rerun a task and check removal. Preserve the evidence against the release hashes.
