# R032 · PostgreSQL 18 settlement recovery retest

All 21 cases in [control.test_pg_grants](../../control/test_pg_grants.py) passed without skips in 9.696 seconds under ordinary Ubuntu WSL2. The test used a disposable PG18 cluster, psycopg 3.3.3 and the Linux worker prerequisites from the [prepaid procedure](pg-grants.md). The cluster was dropped after the run.

    VANDER_PG_GRANTS=18 pg_virtualenv -t -v 18 python3 -B -m unittest -v control.test_pg_grants

## Startup compatibility

Provision a fresh, dedicated expanded database using the current [005 migration](../../control/migrations/005_grants.sql). The new profile is pg-prepaid-v2/linux-dev. Startup checks the completion table's physical column order, types, non-null fields, primary key, job reference and access rights before a worker can launch. The controller requires insert and read access to completion records and refuses mutation rights. The test funder must have no access to these records. Startup also checks the shared retry cursor.

The negative tests changed the profile back to v1, hid the completion table, changed a column type, removed a non-null constraint, removed insert access, granted a column update and granted the funding role deletion rights. Each change prevented startup. Restoring the original definitions permitted startup. Keep older pilots isolated and drain them with their matching binaries. Preserve their journals, outstanding holds and measurements for separate reconciliation. Changing a profile string alone cannot migrate a pilot.

## Recovery behavior

Each sweep reserves a page of at most 128 pending jobs in deadline and job ID order. A shared cursor advances before posting and wraps at the end. Another controller can continue after an interruption. Each debit runs in its own transaction with the existing task lock. A failure retains its hold and lets unrelated postings proceed. The base expiry sweep still runs. If a broken grant invalidates that transaction, the controller retries expiry with a savepoint per nonterminal task and reports the original failure. HTTP admission stays unhealthy on a failed pass or while a pending debit remains.

The fixture recorded nonzero measurements for two tasks and left a third grant idle. It damaged the first completion's lease and advanced the test clock by 40 seconds. The second task settled and the idle hold expired while the first retained 140 units. A separate test removed the first active grant, exercising the expiry fallback. A one-row page and two newly constructed controllers demonstrated progress across the failed page and continued HTTP refusal. After the fixture restored the damaged evidence, the next sweep restored health. A repeat sweep left one sample, journal entry, completion and settlement audit event per job. Wallet spending matched the two debits and remaining holds were zero.

Fault injection used the temporary administrator connection. It is not a repair procedure for deployed data. Preserve disputed evidence and resolve the cause before retrying. The page bound applies to settlement attempts. It does not limit the time spent on locks or the number of tasks that require expiry reconciliation. Independent host supervision and commercial payment qualification remain open.
