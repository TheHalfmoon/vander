# Rolling test evidence

An Ubuntu archive before the final R042 registration fix passed groups of 35 supply/distribution, 17 PostgreSQL, 40 control and worker, 69 metering/reconciliation/custody/runtime and 26 ledger/incident/sleep/edge tests. The separate spent grant drill recorded one delivery and four denials. After the fix the staged R042 implementation passed 41 tests covering vault, custody, ledger, incidents, persistent sleep, replacement recovery and release packaging in 72.455 seconds. These groups overlap. No final-commit total is implied.

Run [replay.sh](replay.sh) from a full checkout with Git history. Store credentials and disposable databases outside Git. Verify each opt-in test executed. Keep HOLD on missing tests, missing production prerequisites or unmet original acceptance criteria.

## Independent installed checks

At 640da36 a clean delivery archive completed the then-current replay. The earlier 7ba16e7 attempt stopped at the SDK command because replay.sh used an unset shell variable. At 29edf91 the shared Edge and TypeScript clients joined the Python workflow. A fresh 29edf91 installation by another reviewer passed on WSL Ubuntu. At 7db6af1 a new PG recovery guard changed one package member. A separate 29edf91 to 7db6af1 upgrade and signed return passed, with 37 samples, 12 shadow micro-USD, five terminated sandboxes, ten omissions rejected, shared browser, catalog, PTY, idle wake and uninstall. See [scope by action](self-hosted.md).

Use [qualify.py](qualify.py) to run the strict profile. The tool requires a clean checkout, Windows Edge through WSL and a new report path outside Git. It discards raw output, requires all 18 Python groups and Node totals, compares the two package digests and checks meter, grant, delegation, guest and teardown results. [Four negative-control groups](test_qualify.py) cover missing results, skips, receipt drift, package substitution and private field exclusion. A result is an observation from the local operator, without independent attestation.

## Clean replay of the reviewed application

[Machine-readable measurements](observed.json) come from c53cab99d35ace1e8101f75f7117310fbf93ca61, tree 4b68943ee4f95560fb413d7770b264e716bda0e7. A clean GitHub checkout was bundled into a new native Linux clone. The documentation verifier, corruption controls, V7 and V8 registers, package reconstruction and cohort validator passed. The working tree remained clean.

337 Python executions in 18 groups plus 14 Node tests passed. Zero failures, skips or cancellations. These are executions with overlapping modules. Separate live drills are excluded from that count. The delegated guest exchange delivered once, denied four requests and reaped the guest. Direct and HTTP metering reported 18 and 25 intervals. HTTP shadow and posted totals matched at six micro-USD. One denied PID and eight throttling periods. I/O delegation absent, Jailer launch HOLD. Both pinned SDK bridges ran against the guest and separate synthetic checks passed. The installed test recorded 36 samples and ten shadow micro-USD, five terminated sandboxes and successful removal.

The current [collector](qualify.py) accepted that completed replay with the stricter positive sample controls. Subsequent collector and source-cache changes are outside the installed package. Keep application, tooling and documentation revisions separate when citing results.
