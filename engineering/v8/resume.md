# Vander development checkpoint

Branch codex/vander-v8-final-engineering-closure, [draft PR 8](https://github.com/TheHalfmoon/vander/pull/8) stacked on V7. Keep main, the previous PRs and release gates unchanged. Reviewed package implementation 7db6af1fe26b0b11e0eb29470db7a1c1b9ca90e3. Current verification tools through 03851c1523c74e143cbc907abfae1bbc3a61c448. The PR head identifies the exact delivery revision. No RC1 or production approval.

R071 completed the first-pass sequence. The last review updates were R032 and R023. All [21 decisions](closure.csv) remain partial. [30 engineering rows](original-30.csv), [71 plus ten](requirements.csv), [20 work orders](work-orders.csv), [reviews](review.md), [current results](acceptance.md) and [release gates](blockers.md) preserve the original scope. Each remaining field gives an independently checkable action.

## Resume R032 with R036

Ordinary x86-64 Ubuntu WSL2, PostgreSQL 18 with pg_virtualenv, psycopg 3, Node 24, Bubblewrap and the Linux worker prerequisites. Use a private disposable cluster. No production connection, payment, customer or host policy change.

    python3 -B engineering/v8/check.py
    python3 -B engineering/v8/packages.py
    VANDER_PG_GRANTS=18 pg_virtualenv -t -v 18 python3 -B -m unittest -v engineering.v8.test_meter_loss
    VANDER_PG_GRANTS=18 pg_virtualenv -t -v 18 python3 -B -m unittest -v control.test_pg_grants

The first interruption leaves 140 units reserved. The stop witness cannot establish the amount. Next run the same kill point with an independently owned measurement journal. Bind a final sample to the existing operation, actor, task, launch lease, original billing period and monotonic counters before worker acknowledgement. Reject missing, replayed, stale and mismatched records. Recover only through the task lock and original cap. Race two controllers, restart both around commit, require exactly one debit and no new authority. Keep missing evidence quarantined. Then repeat R036 multi-epoch and R037 pressure tests. See [the 31-step journey](self-hosted.md) for clean reproduction, [source inputs](source-reuse.md) and [runtime](runtime.md).

Review every newly changed package member before refreshing the [manifest](packages.json). Historical package checks intentionally reject a different current index. Keep the frozen reconstruction for rollback. Never replace a measured failure with a synthetic pass.
