# W05 caller-owned PostgreSQL reservation

This is a private simulation-path integration. No package, pilot, live billing, credentials or customer funds are enabled. The [existing service](../../control/store.py) remains the accounting owner.

## Reproduce

Run under WSL as a regular user. Supply Go 1.23 or later, PostgreSQL 18 with pg_virtualenv and the same psycopg 3.3.3 distribution used for the V5 rollback. The observed run used Go 1.26.8, extracted locally from Ubuntu golang-1.26-go and golang-1.26-src packages using apt-get download and dpkg-deb. No changes to go.mod or system installation.

```sh
export PYTHONPATH="$(realpath ../pgdeps)"
sh docs/vander/race.sh
sh engineering/v3/go-check.sh
python3 -B engineering/v3/mutation.py
sh ledger/go-check.sh
```

The race script prints its own temporary path and stops the cluster. Remove only that owned fixture after retaining evidence. The other scripts use temporary PG18 clusters or disposable mutation copies.

The new gate first removes the eight-scope affordability check on a disposable copy. PostgreSQL independently denies the overspend with SQLSTATE 23514 and the integration test rejects that outcome. The clean run then requires two original TestCap passes and one TestCapCaller pass without skips or caching. The build tag pg18 enables the dedicated transport test. The original acceptance and mutation controls are unchanged.

## Transaction contract

An authenticated caller owns one PostgreSQL READ COMMITTED transaction, including the operation, request identity, journal, audit and outbox. Resolve the stable sandbox ID from the caller's idempotency record and pass the trusted UTC timestamp and fixed 600-second simulation profile. Invoke the Go paths as follows inside that transaction.

```go
err := control.ReserveCreate(control.CallerTx(ctx, tx), ledger.Reserve, task, boxID, ceiling, now.Unix())
```

On **any** error roll back the whole transaction. Never continue a denied create. Commit only after all other control writes succeed. Treat an ambiguous acknowledgement as a replay using the same authenticated request. Stop admissions on invariant failure. The helper attempts no automatic retries. A transaction owner must bound any deadlock retry and reopen the entire transaction. Preserve committed journal entries.

The [control entry](../../control/reserve.go) stages the sandbox and box ceiling, then passes the same transaction to [Reserve](../../ledger/authorizer.go). Only simulation, initial revision 1 and a 140-unit hold are supported. The SQL shares the controller migration, task and organization locks. It checks the sandbox, task, agent, project, organization, prepaid wallet, UTC day and UTC month budgets in stable row order. It records one opening movement and a zero-value start entry. Stable ID and ceiling replay returns the prior create without renewing a closed hold. The test uses real PostgreSQL connections through a [private psycopg test transport](../../ledger/pg_fixture.py). The standard library adapter remains untested against a native Go PostgreSQL driver.

## Observed results

- Original race.sql fixture admitted 10 of 64 requests across 16 clients. The 20 settlement attempts charged 100 total, absorbed 30 and left zero held.
- The original TestOperation and both TestCap runs passed uncached. The fingerprint and both hold mutants failed as expected and all three clean reruns passed.
- The direct integration test injected a statement failure after the opening journal write. A second session saw no provisional writes and rollback left zero boxes, movements, journal entries and held units.
- Two concurrent 200 and 240 ceilings on a 250 task admitted one 140 hold, mirrored across eight budgets. Another task sharing the project was denied. Subminimum, changed ceiling, changed amount and stale revision failed. Exact replay preserved one movement.
- The existing service settled the committed Go hold and closed it. Repeating a five-unit refund produced one credit. Final held was zero, gross charged 12, net seven, balanced postings and no movement sequence gap. UTC rollover remains covered by the original HTTP TestCap fixture.

The Go helper is invoked only in the private test path. Public routing, complete Go ownership of the authenticated W03 transaction, distributed renewable grants, automatic admission shutdown, independent funding and release approval remain open.
