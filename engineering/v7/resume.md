# Vander sequential engineering checkpoint

Draft [PR 7](https://github.com/TheHalfmoon/vander/pull/7) stacks on V6 62743e80f1da34696431f692d23876490ed56f39. Preserve all earlier draft branches. All eleven production decisions remain HOLD. No release, customer data, billing, new privileges or production infrastructure.

## Reconstruct

Use git clone -c core.autocrlf=false --single-branch -b codex/vander-v7-sequential-closure https://github.com/TheHalfmoon/vander.git in a private workspace. Retain history. Compare git rev-parse HEAD to git ls-remote origin refs/heads/codex/vander-v7-sequential-closure. Run python -B engineering/v7/check.py and python -B engineering/v7/performance.py. Read [original register](requirements.csv), [queue](closure.csv), [work orders](work-orders.csv), [decisions](decisions.json) and [dashboard](dashboard.html). A missing decision inherits V6 evidence. Each recorded decision links the exact implementation and independent assessment. No historical test count is a clean-head run.

Use [V6 bootstrap](../v6/resume.md) and [PG18](../v6/pg.md) for local dependencies and the pinned previous reader. Use disposable private databases. Read [dispatch](pg.md), [witness](witness.md), [client parity](wire.md), [hosted identity](identity.md), [supply evidence](provenance.md) and [upgrade](upgrade.md). R023 remains partial, with publisher and rights evidence outstanding and further build reconciliation required. R024 covers compatible local SQLite generations only. A live VM upgrade remains forward-only.

## Active work

R030 follows the first five recorded decisions. Rebuild the verified assets per [provenance](provenance.md) as a non-root Ubuntu WSL2 user with KVM and user systemd delegation. Use the local development profile only. From the checkout run

    export VANDER_CELL_ASSETS=$(realpath ../dev-assets)
    python3 -B -m unittest -v lab.test_guardian control.test_microvm.Crash lab.test_pre_stage control.test_microvm.Journey
    python3 -B distribution/accept_vm.py --assets "$VANDER_CELL_ASSETS"

Resolve any guest journey failure and independent guardian findings, repeat on the exact candidate and record the decision before accepting R031. Follow the remaining closure.csv order. Preserve the [pre-guardian measurements](performance.md) separately. Never downgrade a production threshold to make the WSL fixture pass.
