# Rolling test evidence

An Ubuntu archive before the final R042 registration fix passed groups of 35 supply/distribution, 17 PostgreSQL, 40 control and worker, 69 metering/reconciliation/custody/runtime and 26 ledger/incident/sleep/edge tests. The separate spent grant drill recorded one delivery and four denials. After the fix the staged R042 implementation passed 41 tests covering vault, custody, ledger, incidents, persistent sleep, replacement recovery and release packaging in 72.455 seconds. These groups overlap. No final-commit total is implied.

Run [replay.sh](replay.sh) from a full checkout with Git history. Store credentials and disposable databases outside Git. Verify each opt-in test executed. Keep HOLD on missing tests, missing production prerequisites or unmet original acceptance criteria.
