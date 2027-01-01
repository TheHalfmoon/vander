# R032 - Transactional prepaid grants on PostgreSQL 18

Scope is the trusted local Linux development worker, a dedicated PostgreSQL 18 cluster and controlled prepaid records. This path cannot authorize payment-provider traffic or untrusted tenant execution. It reuses the existing HTTP service, request-key ledger, grant controller, command queue, hold and journal transactions, immutable audit events and transactional outbox. The local authority is a separately provisioned database role.

## Reproduce

Use an ordinary Linux user with pg_virtualenv, PostgreSQL 18, psycopg 3, bubblewrap and the worker prerequisites. The fixture verifies the disposable cluster marker and configuration path, initializes a private database, assigns fresh random credentials and drops the temporary cluster on exit.

    VANDER_PG_GRANTS=18 pg_virtualenv -t -v 18 python3 -B -m unittest -v control.test_pg_grants

Ten tests passed on Ubuntu WSL2. No skipped cases. Two service instances shared the database. The cases include two simultaneous claimants for one ticket, simultaneous execution attempts, eight contending renewals, a lost HTTP acknowledgement replayed at another controller, abrupt subprocess exit after publishing but before commit, real Linux pwd, expiry, active revocation, stale lease refusal, unauthorized renewal, duplicate funding and denied replacement after settlement. Two tasks with 140 units in one funded wallet obtained exactly one 140-unit hold. Tests compare the sandbox, task, agent, project, organization and wallet to settled entries, and require the matching outbox records.

## Provision and operate

1. Start with a new dedicated database. Stop every ordinary reader and controller before enrollment. Use the existing Service bootstrap in linux-dev, apply control/roles.sql and perform the expanded PG18 migration. The reference fixture is engineering/v6/pg_cutover.py. Do not start the old profile after conversion.
2. Run control.pg_grants.install(admin_dsn) as the schema administrator. This one-time migration requires an empty cell with no boxes, credentials or outstanding balances. The active grants and test receipts occupy a separate schema. A failed migration rolls back the profile and role changes atomically.
3. Use an ordinary vander_service member login for PgRenewableService(service_dsn, owner). The controller refuses a combined funding and service role. Use a separate login granted only vander_test_funder for control.pg_grants.fund(funder_dsn, org, amount, reference). Use positive integer shadow micro-USD and globally unique stable opaque receipt references. A repeated identical receipt returns False. A conflicting reuse fails. The test funder may insert but cannot update or delete. Do not pass login URLs through command-line arguments or application logs.
4. Use normal key issuance and sandbox creation. Send an empty POST to /v1/sandboxes/{box}/renew with the issuing task bearer, a new Idempotency-Key and quoted If-Match revision. On transport failure retry the original request unchanged. Read the latest revision after each settlement or rotation. Keep the sweeper running.
5. For reversal, drain workers, reconcile balances and export the ledger before retiring the dedicated cell. Do not run a previous reader against a prepaid database. Retain the previous empty cell separately. In-place conversion to an unfunded runtime could circumvent reservations.

## Invariants and limits

- PostgreSQL clock_timestamp determines grant validity. A 30-second window ends earlier on actor expiry, sandbox expiry or UTC rollover. A running job can rotate its grant with the same hold before the old window closes. Rotation cannot extend a command's own execution deadline. A new command needs a confirmed prior settlement.
- The organization transaction lock orders funding additions, reservations and settlements across tasks. Gross credits from the separate funding role bound wallet spent plus held. The existing canonical budget locks still enforce all six scopes and the daily and monthly limits. Funding is additive only. A provider chargeback feed would require a separate suspension and reconciliation protocol.
- A failed replacement reservation rolls back to the renewal savepoint. The preceding debit remains and the sandbox pauses. Claims, credential revocation and settlement share the task lock. Unconfirmed stops keep the hold under the existing quarantine policy. Outbox delivery can repeat. Deduplicate on event ID and fence by revision.
- A database transaction cannot prove physical process death or enforce time against a stalled host. The worker runs bounded commands with its existing independent timeout. Cross-host time, supervisor independence, continuous long-running guest enforcement, external dispatch, Go and Firecracker parity and provider-backed funding remain outside this evidence. No production qualification is claimed.

## Integrated service

On a new expanded cluster prepared using engineering/v6/pg.md and roles.sql, call control.pg_grants.install(admin_dsn) before issuing credentials. Use a separate restricted login with vander_test_funder membership and call control.pg_grants.fund(funder_dsn, org, amount, reference) after organization creation. Never place either administrative connection in the service environment. Use VANDER_DB for the regular service login and the existing VANDER_OWNER enrollment. Launch with

    python3 -B -m control --backend linux-dev --renewable-grants --provisioned --tenant-schema expanded

The expanded schema rollback refuses prepaid state. Keep this profile separate from dispatch, hosted identity, pooling and automatic wake. A launch rechecks available time at claim consumption and immediately before starting the Linux monitor. The 14-case integrated run additionally checks CLI startup, migration rollback refusal, remaining launch time and the 200/240 ceiling race on a shared 250-unit task. One 140-unit hold survived, and revocation released both daily and monthly reservations. The SQLite timing fixture now advances the clock after launch to exercise the intended settlement-time quarantine. A separate late claim test proves the new guard prevents launch. Forty regression checks passed with Node 24.

## Pending debit recovery

A completed run enters a measured state under the existing quarantine index. Recorded completions are immutable to the service. The next financial transaction either renews under current authorization or closes without renewal after expiry. Its journal charges the original period. A sweep retries up to 128 pending operations, each under the task lock. The issuer cannot start another job against a pending debit. Retry after a lost response returns without a second posting. An unconfirmed measurement has no automatic release. This is an initial schema for fresh development clusters. Provision from the latest 005 script and never reuse a pilot schema that lacks the completions table.

Use the [v2 schema and recovery procedure](grant-retest.md) for current installations. The earlier counts above describe development iterations.

Do not resolve a missing measurement with the generic zero-cost stop witness. Preserve the full reservation and execution record for independent reconciliation. Run VANDER_PG_GRANTS=18 pg_virtualenv -t -v 18 python3 -B -m unittest -v engineering.v8.test_meter_loss in its own disposable cluster. One child exits immediately after real pwd. The second test uses controlled nonzero counters to verify billing after revocation.
