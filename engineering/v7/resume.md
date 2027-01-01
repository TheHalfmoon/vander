# Vander sequential engineering checkpoint

Draft [PR 7](https://github.com/TheHalfmoon/vander/pull/7) stacks on V6 62743e80f1da34696431f692d23876490ed56f39. Preserve all earlier draft branches. All eleven production decisions remain HOLD. No release, customer data, billing, new privileges or production infrastructure.

## Reconstruct

Use git clone -c core.autocrlf=false --single-branch -b codex/vander-v7-sequential-closure https://github.com/TheHalfmoon/vander.git in a private workspace. Retain history. Compare git rev-parse HEAD to git ls-remote origin refs/heads/codex/vander-v7-sequential-closure. Run python -B engineering/v7/check.py and python -B engineering/v7/performance.py. Read [original register](requirements.csv), [queue](closure.csv), [work orders](work-orders.csv), [decisions](decisions.json) and [dashboard](dashboard.html). A missing decision inherits V6 evidence. Each recorded decision links the exact implementation and independent assessment. No historical test count is a clean-head run.

Use [V6 bootstrap](../v6/resume.md) and [PG18](../v6/pg.md) for local dependencies and the pinned previous reader. Use disposable private databases. Read [dispatch](pg.md), [witness](witness.md), [client parity](wire.md), [hosted identity](identity.md), [supply evidence](provenance.md) and [upgrade](upgrade.md). R023 remains partial, with publisher and rights evidence outstanding and further build reconciliation required. R024 covers compatible local SQLite generations only. VM return requires a later signed sequence and compatible state.

## Active work

Verified implementation checkpoint e80546bb558b7fbbfbeb86a978404b2a077eaa11 on codex/vander-v7-sequential-closure. R071 is the last of 30 recorded decisions at 997dd74. R028, R031 and R045 are accepted for their stated profiles. R027 R029 R024 R030 R033 R069 need external qualification. W00 accepted and W03 conditional. The following engineering rows remain partial.

R023 R032 R036 R037 R038 R039 R040 R041 R042 R046 R048 R049 R050 R051 R052 R053 R054 R055 R056 R066 R071

Read [installation](self-hosted.md), [results](acceptance.md), [reviews](review.md), [dependencies](blockers.md) and [next work](integration.md). The [queue](closure.csv) specifies implementation, review and external dependencies separately. Use the [pinned inputs](provenance.md) on ordinary Linux with user systemd scopes. Prefer Linux-native private storage to a mounted Windows tree. Do not change the production eligibility checks.

The console, four-client VM PTY, live SDK lifecycle translations and W17 capture validator have now run. Continue R023 by mapping static linker inputs to independently verified notices and R032 by adding atomic funded renewals under competing PostgreSQL controllers. Reproduce the interrupted restore before broadening the VM profile. Recheck the [panel findings](review.md). Run from a new clone

    export VANDER_CELL_ASSETS=$(realpath ../dev-assets)
    python3 -B -m unittest -v control.test_microvm.Journey.test_restore_loss distribution.test_deletion supply.test_readiness
    python3 -B distribution/accept_vm.py --assets "$VANDER_CELL_ASSETS" --desktop
    python3 -B engineering/v7/check.py

Use Node 24 for TypeScript. Run the affected negative and recovery tests and request focused independent review. Commit source and review evidence separately. Run python -B engineering/v7/check.py --build after updating decisions.json. Recheck the generated files without --build before publishing. Never infer qualification from the [pre-guardian timing cohort](performance.md).
