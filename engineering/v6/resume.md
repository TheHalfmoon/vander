# Resume Vander from GitHub

Private trusted development only. V6 continues V5 ee9ec31d57a74b9518e38891a2328422850225d3. Reviewed implementation 3e515666f63af4190d6528424002cdfa91fa6da2. This is an incomplete engineering checkpoint on [draft 6](https://github.com/TheHalfmoon/vander/pull/6). No merge, tag, release, pilot or production authorization. The head adds evidence. Resolve it from the remote before starting.

```sh
git clone -c core.autocrlf=false --single-branch -b codex/vander-v6-engineering-closure https://github.com/TheHalfmoon/vander.git
cd vander
git ls-remote origin refs/heads/codex/vander-v6-engineering-closure
git log -1 --format='%H %T'
git diff --exit-code "$(cat engineering/v6/implementation.sha)" HEAD -- . ':(exclude)engineering/v6'
python -B engineering/v6/check.py
python -B engineering/v6/current.py
```

Read the [implementation](implementation.md), [acceptance](acceptance.md), [review](review.md), [register](closure.csv), [orders](work-orders.csv), [dashboard](dashboard.html) and [decisions](blockers.md). All 30 remain open, W00 accepted, W01–W19 open. No later phase is claimed.

## First next change

Take R027 first. In a new disposable PG18 fixture, provision two project-bound worker users. Extract the transaction in control/jobs.py claim into a narrow operation with authenticated project mapping, exact epoch, task lock, live lease and single-use claim. Deny a foreign job before payload disclosure and never grant unscoped job updates. Compare the existing and new callers against the same queue. Test simultaneous claims, service revocation and kill just before and after commit. Reopen with a stale worker. Prove one launch and settlement, no hold release on ambiguous death, no cross-project payload and clean rollback. Keep 002 offline until all catalog and authorization cases pass. Then move owner enrollment and revocation into the same PG transaction, exercise SDK cancellation across reconnects and rerun W03 plus W01 dependencies. See [open review issues](delta6.md).

In parallel, the next runtime experiment is to separate artifact copy from guest readiness with a bounded staging queue and an independent fence. Repeat matched native-host cold cohorts without concurrent builds. Integrate the authenticated Go reservation with outbox writes and receipts. Extend the signed installer with monotonic deletion proofs and negative stale restore tests. Keep synthetic provider interception until explicitly authorized live qualification. These changes can begin without spending money.

## Reproduction

Use [prerequisites](../v4/acceptance.md), [assets](../v3/wsl.md), [PG18 driver and Go](ledger.md), [runtime](runtime.md), [desktop](desktop.md), [identity](identity.md), [wire](wire.md) and [client recapture](compatibility.md). Use a fresh private workspace and sibling directories. Include control and docs/vander/api.json in the [V3 archive](pg.md). Prepare ../dev-assets, ../pgdeps and ../sdk6 as documented. On Windows with Ubuntu WSL and pwsh 7.4+, run from the repo root, one selection at a time. Keep other virtual PG clusters stopped only if they belong to this test. Never interrupt an unrelated service.

```powershell
python -m pip install --no-compile --no-cache-dir --require-hashes --no-deps --target ../pgdeps -r engineering/v6/pgdeps.txt
pwsh -NoProfile -File engineering/v6/clean.ps1
pwsh -NoProfile -File engineering/v6/regression.ps1
```

The rolling selection downloads temporary Ubuntu Go packages and needs the documented Node path. Inspect the printed private Go and race directories and remove only your own disposable data after verification. Public downloads are hash-checked where specified. No build relies on private chat state, a stored secret or a pre-existing Vander checkout. Preserve all [release holds](blockers.md).
