# R027 independent re-review

**B — Engineering complete, external qualification pending**

Reviewed commit 188c2b20e4c76e179250075dc994b13b8437aa0c from Git objects, excluding subsequent workspace changes. No open blocker or major finding in the scoped local implementation. All five earlier findings are addressed.

- control/witness.py now retains evidence through fencing after launch, verifies the exact binding and empty scope again, and commits signed evidence with the outbox. control/test_witness.py checks restart, stale and missing evidence, a wrong key, idempotent release and no charge.
- control/__main__.py disables embedded consumers for scoped PG. engineering/v7/pg.py kills the HTTP controller and an active child, then separately rotates the generation during a real run. The reopened controller retains the hold until verified release.
- control/migrations/003_dispatch.sql applies matching elevated-role exclusions at claim and authorization. The scoped drill checks forbidden direct writes, foreign claims, role changes, a four-way claim race and duplicate dispatch with one sample and journal entry.
- dispatch.prune deletes only terminal tickets in batches of up to 128. The scoped drill checks the empty ticket table after sweep.
- The reversal drill rejects an active queue and enabled bindings, verifies the pinned reader at a4f0fc1d814799393380e64e95485371cbef0f3f, checks unchanged credentials and drains signed events including a leased delivery.

**Evidence.** I ran python -B -m unittest control.test_recovery against an isolated archive of the exact commit. Six passed on Windows and one Linux-only test skipped. I inspected the supplied allpg.log and go.log without starting a second cluster. They show 18 local and 10 PG tests passing, 30 signed previous-reader deliveries in the scoped drill, two SIGKILL boundaries in the crash drill, and 18 deliveries with zero stale spawns and zero final held units in the cutover drill. Go operation and cap tests passed, with all three mutants rejected. The supplied logs do not themselves attest the Git SHA.

**Remaining qualification.** The supervisor is a separate process on the same trusted Linux host. Independent-host qualification and external security approval remain outstanding. If the supervisor dies before recording evidence, the hold remains quarantined pending independent confirmation. No production approval is implied.
