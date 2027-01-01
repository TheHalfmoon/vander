# Vander sequential engineering checkpoint

Draft [PR 7](https://github.com/TheHalfmoon/vander/pull/7) stacks on V6 62743e80f1da34696431f692d23876490ed56f39. Preserve all earlier draft branches. All eleven production decisions remain HOLD. No release, customer data, billing, new privileges or production infrastructure.

## Reconstruct

Use git clone -c core.autocrlf=false --single-branch -b codex/vander-v7-sequential-closure https://github.com/TheHalfmoon/vander.git in a private workspace. Retain history. Compare git rev-parse HEAD to git ls-remote origin refs/heads/codex/vander-v7-sequential-closure. Run python -B engineering/v7/check.py and python -B engineering/v7/performance.py. Read [original register](requirements.csv), [queue](closure.csv), [work orders](work-orders.csv), [decisions](decisions.json) and [dashboard](dashboard.html). A missing decision inherits V6 evidence. Each recorded decision links the exact implementation and independent assessment. No historical test count is a clean-head run.

Use [V6 bootstrap](../v6/resume.md) and [PG18](../v6/pg.md) for local dependencies and the pinned previous reader. Use disposable private databases. Read [dispatch](pg.md), [witness](witness.md), [client parity](wire.md), [hosted identity](identity.md), [supply evidence](provenance.md) and [upgrade](upgrade.md). R023 remains partial, with publisher and rights evidence outstanding and further build reconciliation required. R024 covers compatible local SQLite generations only. A live VM upgrade remains forward-only.

## Active work

Verified remote implementation checkpoint 9a29c9cc6fd2ec169fd792af1f517d2d2e794842. Current queue position follows R046. Next decision is R048. Outstanding decisions include R048 R049 R050 R051 R052 R053 R054 R055 R056 R066 R069 R071. Earlier partial work stays open in [the queue](closure.csv). Only W00 accepted. W03 engineering passed with external conditions.

R048 is implemented at this checkpoint. Run python -B -m unittest commercial.test_adapter commercial.test_webhook commercial.test_handoff and independently confirm refund replay against the provider statement before recording the decision. R049 follows.

Rebuild pinned inputs as described in [provenance](provenance.md). Use Node 24 and ordinary Ubuntu with user scopes. Review [installation](self-hosted.md), [results](acceptance.md), [independent findings](review.md) and [remaining dependencies](blockers.md). Re-run the affected fixture and its negative controls, commit implementation and review separately, update decisions.json and regenerate with python -B engineering/v7/check.py --build. Run the checker without --build before publishing. Preserve earlier [performance measurements](performance.md) separately.
