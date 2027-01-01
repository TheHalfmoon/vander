# R027 process loss and scoped reads on PostgreSQL 18

Run from the repository root with the WSL Python dependencies from [pg.md](pg.md). Use a fresh disposable cluster for this command alone. The fixture checks the pg_virtualenv marker, server version and configuration path before creating a database.

```sh
PYTHONPATH=../pgdeps pg_virtualenv -t -v 18 python3 -B engineering/v6/pg_crash.py
```

## Observed behavior

The PG18.7 run passed with two SIGKILL exits, two boxes, two create outbox events, two project readers, two project workers, a retired cutover snapshot and four retired operation responses. The cluster was dropped on exit.

Each project has its own task and developer credential under the same organization. After migration 001, a child runs the loopback HTTP handler synchronously for a single create request with the application login. The first child dies inside the transaction after all writes and before commit. The second case kills a different child after transaction exit and before returning to the handler. The client requires a disconnected socket without a response and the parent checks each process exit signal. PostgreSQL remains up.

An independent connection takes the deployment lock before checking for effects. The first case has no receipt, box, operation, reservation or create audit entry before replay. The second has a durable receipt linked to one operation, one box, one hold movement and one audit event with a matching outbox row. Two fresh controller processes per case replay the same HTTP request. The drill checks identical tickets and event IDs, row counts and held amounts at box and task level. No guest runs. This covers controller loss at the two transaction boundaries. It leaves database failure, failover, live worker execution and power loss untested.

## Sealed read profile

[002_scope.sql](../../control/migrations/002_scope.sql) is a reversible profile confined to the disposable fixture. Stop admission and workers. The two queued commands supply data for read checks only. The fixture refuses an existing RLS boundary, retains both projection rows, rejects rollback while mappings remain, disconnects and removes dedicated logins and applies [the down migration](../../control/migrations/002_down.sql) in a single admin transaction. Verify the restored catalog, both historical rows and restricted application preflight. Both ticket replays must recover the same operation IDs. No concurrent administrator or schema changes are permitted during this offline exercise. Discard the cluster afterward.

Each login belongs to just one read group. An administrator binds its session user name to one project. Remove mappings before dropping or reusing names. The policies follow the task and box relationships, including an actor/task check for worker job reads. Composite foreign keys prohibit cross-task fork parents and mismatched job/operation boxes. Readers see task and box rows and selected operation columns. Workers can also read credential IDs and tasks plus selected job fields including payload. Neither can read credential digests, operation frames, files, audit or request records, or update job state. The test checks both projects with a misleading client setting, group role selection, forbidden role changes, attempted policy disablement and explicit row security opt-out.

The profiles provide constrained reads only. They cannot run the regular controller or claim work. The default controller remains a trusted multi-project principal. Administrative logins bypass these policies and the fixture uses one for cleanup and retirement. This drill does not establish isolation for live service writes or a compromised privileged process.

## Replay retention in the fixture

The synthetic clock and a 60-second retention setting keep both credentials valid for the boundary test. After expiry and sweep, the create tickets still replay at exactly expiry plus 60 seconds. One second later the operator retires four eligible responses across create and command operations. A second retirement changes nothing. Matching create retries return 410 and changed bodies return 409. The two original boxes remain with zero held balance. The request keys and fingerprints remain as tombstones for the database lifetime. This test sets no production retention period or backup deletion policy.
