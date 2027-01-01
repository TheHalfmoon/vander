# R027 · Transactional PG18 dispatch

The original acceptance criterion is crash during operation and replay. The V7 checks extend this to the real restricted login, controller and worker death, project isolation, fencing, financial safety, rollback and compatibility. Keep the production host and independent security decisions separate.

## Trust boundary

Use the dedicated PostgreSQL 18 linux-dev database after [001](../v6/pg.md). Stop servers and workers before changing the schema. Do not combine this with the temporary 002 reader exercise. As a trusted database administrator call `control.dispatch.install(admin_dsn)` inside a private administrative process. This checks the expanded schema signature and empty active queue and applies [003](../../control/migrations/003_dispatch.sql) in one transaction. The control login remains trusted for multiple projects. Isolate it from the runner. Protect the independent witness key, operator channel and database administrators. Nothing here authorizes a commercial workload.

Provision fresh LOGIN roles without elevated attributes. Give each only membership of vander_claimant and set short connection, lock and idle transaction timeouts. For each role insert its pg_roles OID, login name, existing project and controller seconds limit into dispatch.binding with an administrator connection. Use bound values as in [pg.py](pg.py). Never reuse a login mapping. To disable, set enabled=false and rotate generation to gen_random_uuid() together. Cut off old login access. To replace, provision a different role and binding. Old tickets cannot authorize further execution. Do not change projects in place.

Start the provisioned API with `python3 -B -m control --backend linux-dev --provisioned --tenant-schema expanded` using private VANDER_DB and VANDER_OWNER. The dispatch namespace turns off embedded consumers. Use the [witness](witness.md) for scoped execution. A missing worker leaves the queue subject to its ordinary deadline. The restricted claimant can request only its own project and cannot see payloads, balances, secrets or ticket rows. The SQL capability checks session identity, project, task, actor, operation, expiry, active hold and UTC day. Only the restricted function owner can transition jobs on behalf of the claimant. A trusted controller can still perform regular writes. This boundary does not protect against compromise of that controller.

The SQL function takes the shared deployment lock and a nonblocking task lock matching the controller. It commits a random lease, worker generation, audit event and outbox row atomically. The trusted dispatcher reads the payload once after commit under the task lock. If that read is lost, the running job expires without a launch. A second launch attempt cannot fail the winner. Launch, stream and settlement check the same lease, generation and live authority. Quarantine retains the hold on ambiguous death. A verified stop receipt is replayable. Ordinary sweeps prune up to 128 terminal tickets at a time. The operation history, settlement journal and witness audit remain. Response retirement preserves conflict tombstones.

## Reversal

Stop admission and drain all operations, including quarantine using independent proof. Disable all bindings. Call `control.dispatch.install(admin_dsn,reverse=True)`. There is no cascading drop. Preserve the public audit, outbox and credentials. Check expanded preflight before reversing 001 using the migration login. The previous reader requires both control and docs/vander/api.json at the pinned V3 commit. The drill holds one claim for 60 simulated seconds, verifies the signed delivery set before and after lease expiry and compares the original credential rows.

## Reproduce

Use [V6 setup](../v6/resume.md), its hash-locked PG dependencies and [pinned archive recipe](../v6/pg.md). Run each command separately from the repository in Ubuntu with a regular user, Python with cryptography, Bubblewrap and disposable PG18 clusters. Run with assertions enabled. Never use a shared cluster.

```sh
export PYTHONPATH="$(realpath ../pgdeps)"
python3 -B engineering/v3/mutation.py
sh engineering/v3/go-check.sh
VANDER_RECOVERY_LINUX=1 python3 -B -m unittest runner.test_worker control.test_witness control.test_recovery
VANDER_RECOVERY_PG=18 VANDER_RECOVERY_LINUX=1 pg_virtualenv -t -v 18 python3 -B -m unittest control.test_recovery control.test_witness
pg_virtualenv -t -v 18 python3 -B engineering/v7/pg.py ../base
pg_virtualenv -t -v 18 python3 -B engineering/v6/pg_crash.py
pg_virtualenv -t -v 18 python3 -B engineering/v6/pg_cutover.py ../base
```

The two-project drill sent a command over HTTP, killed the API and then killed the active child. The supervisor reaped descendants and a reopened controller verified the proof. A second drill rotated the worker generation during execution. A four-way race yielded one claim. A duplicate during launch and a retry after settlement produced one sample, one journal entry and one claim event. PG18 denied direct writes and cross-project claims. The pinned reader drained 30 signed events including the leased event. Retain the [independent findings](pg-initial.md) as historical context.
