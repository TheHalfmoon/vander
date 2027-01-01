# W03 independent implementation readiness review

**B — Engineering complete, external qualification pending.** I sign off the local W03 control checks for a8fe4150193a7902ca80d608f382c6a7f0315fad. No unresolved local blocker or major finding. The order row at this commit still carries the V6 default C with ten pending checks. This review supplies the independent decision for the next matrix update. R027 needs independent witness host and security qualification. R029 needs a managed identity tenant and independent security review. Production authorization remains pending.

## Direct replay

I used a clean Git archive of the tested SHA. Windows ran the planning and HTTP checks. Ubuntu WSL used Go 1.26.8 linux/amd64, GOENV and GOPROXY off, GOTOOLCHAIN local, isolated build cache, Python with the V6 PG dependencies and disposable PostgreSQL 18. Synthetic tenants and loopback HTTP incurred USD 0 incremental spend. Go installation used temporary Ubuntu packages. No live tenant or commercial service was used.

Commands from the archive root follow. The Go wrapper sets VANDER_GO_PG=18 under pg_virtualenv and runs go test ./control -run '^TestOperation$' -count=1 -v with explicit RUN and PASS checks and skip, cache and empty-result rejection.

~~~sh
python -B docs/vander/verify.py
python -B -m unittest control.test_wire
export PYTHONPATH="$(realpath ../pgdeps)"
python3 -B engineering/v3/mutation.py
sh engineering/v3/go-check.sh
~~~

Raw output excerpts from those runs follow.

~~~text
PASS 71 requirements, 20 orders, 17 operations, 14 mixes, 8 tests, 2 client replays, latency selftest, links, generated views and manifest
..........
----------------------------------------------------------------------
Ran 10 tests in 15.934s

OK
control TestOperation mutant rejected
control TestOperation clean pass
Creating new PostgreSQL cluster 18/regress ...
=== RUN   TestOperation
--- PASS: TestOperation (13.09s)
PASS
ok  	vander.local/acceptance/control	13.108s
~~~

The SQLite negative control in engineering/v3/mutation.py replaces the fingerprint comparison with True in a disposable copy. It requires a failing TestOperation and a 409 diagnostic before restoring the comparison and requiring a clean pass. This demonstrates sensitivity to changed-body replay. The PostgreSQL run tested the original implementation. The review cannot establish historical test-first chronology.

## Matrix and telemetry

- W00 is accepted in the inherited matrix. The planning replay above passed.
- R026 retains A. Recalculating ADR 1 in docs/vander/architecture.md yields 2.30, 3.80, 2.85 and 3.30 in table order. The alternate weights favor stock 3.85 over Embed 3.25. The comparison limits in engineering/v3/language-decision.md keep Python as transaction owner. Go provides the HTTP acceptance client. No production rewrite is qualified.
- R027 retains B. In control/operations_test.go lines 4–29, two 202 responses share one operation ID and one resource ID. The list contains one sandbox. The changed budget returns 409. These are asserted observations. The test prints no identifiers.
- R028 retains A for the local contract. The ten wire tests include lost acknowledgement and mid-stream deadline handling. The earlier four-client review and timer follow-up are in engineering/v7/wire-review.md and engineering/v7/identity-review.md.
- R029 retains B. The named test requires 409 KEY_ALREADY_ISSUED with an empty token, 403 for non-owner issuance, 404 for the foreign task, 204 on owner revocation and 401 on subsequent replay. control/service.py lines 100–165 authenticates before replay and stores only the credential ID on issuance. control/owners.py checks owner membership and task. The cross-project and two-replica cases use the separate PG drills.

## Recovery evidence

I reviewed the supplied PG18 results and the corresponding code. The earlier scoped drill in engineering/v7/pg.py kills the serving controller, resolves the abandoned claim and quarantined launch, disables worker bindings, reverses dispatch and tenant migrations and drains signed events through the pinned previous reader, including one leased event. It requires unchanged credentials and zero undelivered events. Stopping the controller closes admission during reversal. The separate V6 crash drill checks replay across both create commit boundaries. The reviewed dispatch drill, jobs, witness, dispatch module and migration 003 are unchanged from 188c2b2. The identity drill, enterprise code, owners and service are unchanged from 4b157f2.

Supplied output excerpts follow. These logs lack embedded Git SHAs. My additional pg.py attempt stopped before the drill because git ls-tree needs a Git checkout. The subsequent identity commands in that chain did not run. Use a full checkout for the reproduction commands in engineering/v7/pg.md and engineering/v7/identity.md.

~~~text
PASS signed previous-reader delivery 30
PASS PG18 scoped claims, rollback, contention, disappearance, stale settlement, quarantine, reversal
{"sigkill": ["before", "after"], "boxes": 2, "create_events": 2, "project_readers": 2, "project_workers": 2, "scope_reversed": true, "retired": 4}
{"tenants": 2, "credentials": 4, "stale_spawns": 0, "delivered": 18, "boxes": 1, "held_u": 0}
PASS missing enrollment refused, downgrade refused, operator keys and statements denied with and without flag
PASS PG18 hosted enrollment, PKCE/MFA, signed sync rollback, two-controller revocation, fail closed
~~~
