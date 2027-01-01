# W03 PG18 cutover and replica checks

Run in private WSL with the V4 prerequisites and an empty sibling directory. The pinned V3 reader imports the API schema at module load. Include it in the archive in addition to the control package. Use the verified pinned tree with LF line endings.

```sh
mkdir ../base
git archive a4f0fc1d814799393380e64e95485371cbef0f3f control docs/vander/api.json | tar -x -C ../base
PYTHONPATH=../pgdeps pg_virtualenv -t -v 18 python3 -B engineering/v5/rollback.py ../base
PYTHONPATH=../pgdeps pg_virtualenv -t -v 18 python3 -B engineering/v6/pg_cutover.py ../base
python3 -B -m unittest control.test_replica control.test_team enterprise.test_bridge control.test_service
```

The V5 drill first failed without the API file. With the full archive it delivered three events in four attempts after one lost ACK. The V6 drill observed two initial organizations, four historical credentials, no stale launches, 18 signed deliveries, one box and zero remaining task hold. The separate SQLite selection passed 20 cases, including two new replica cases.

## Offline procedure for this fixture

1. Use only a fresh dedicated disposable PG18 database. Keep administrative DDL and all external admission offline. The fixture creates temporary cluster roles with separate application, migration and delivery logins. The migration principal owns tasks and the added objects, can create in public and can read specified columns of credentials, audit and jobs. It cannot change credentials or delivery claims. Keep this trusted role separate from application processes.
2. Drain workers. The migration takes the control plane's exclusive advisory lock and refuses any unresolved job. An expired prelaunch claim is reconciled through the existing sweep. The test resumes the suspended claim through the real worker launch guard with the runner mocked and checks that it never spawns. Launched jobs require established recovery procedures.
3. Call `control.migration.migrate(migration_dsn)`. The transaction rejects an unknown catalog fingerprint, conflicting project parents or malformed owner catalog records. It backfills project ownership from tasks and project-parent audit rows. A trigger and deferred composite foreign key preserve positional inserts and reject contradictory task placement. A separate cutover projection records the original credential scope, expiry and revocation without secrets. Live requests still consult authoritative credentials. Retry returns false if the target shape is already present. An injected post-DDL mismatch proves transactional rollback.
4. Run `control.migration.preflight(client_dsn)` before selecting the expanded reader. Use the controller flags `--provisioned --tenant-schema expanded` to enforce this before serving or `--tenant-schema previous` for the original layout. The option is explicit to preserve V5 callers. The drill uses an incompatible deadline type and a login lacking snapshot access as negative controls. Two independent controllers observe rotation and revocation on the same PostgreSQL primary. The SQLite cases cover local Bridge disable, cross-project access and duplicate replay.
5. To roll back, keep creation and workers offline. The pinned V3 process uses only dispatcher permissions against the expanded schema. It skips an unexpired claim, then delivers it when the synthetic clock passes expiry. Verify signed event IDs against durable pending events. Call `migrate(migration_dsn, rollback=True)` and `preflight(client_dsn, previous=True)` before resuming the prior shape. Down removes the added guards and cutover projection. It leaves tasks, audit, credentials, requests, outbox and accounting in place. The fixture reopens the current controller, verifies original scopes and the same create receipt and releases the hold.

## Limits

The catalog fingerprints cover the dedicated public schema on the tested PG18 installation and intentionally fail closed on unrecognized shapes. Permissions are tested separately. The cutover projection has no automatic expiry while expanded. Its retention and any protected export require an operator decision before deployment. Keep the migration login trusted and exclude concurrent administrative changes throughout. The service remains a trusted multi-tenant process. This drill does not establish tenant isolation against a compromised application login, external identity-provider lifecycle, asynchronous replica consistency, live writer switching or independent release approval.
