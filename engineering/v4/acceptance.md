# Reproduction ledger

Reproduced V3 delivery a4f0fc1d814799393380e64e95485371cbef0f3f in an isolated archive before changes. Use the [V3 OS-specific selections](../v3/acceptance.md), including its [WSL cases](../v3/wsl.md), [Go probes](../v3/go-check.sh), [journey](../v3/journey.sh) and [mutants](../v3/mutation.py). The PostgreSQL drivers and temporary Go toolchain are test dependencies. Use no external database credentials. The control suite creates disposable local PG18 clusters.

|V4 selection|Passes|Accounting|
|---|---:|---|
|V3 selections|216|Original 186 distinct plus 30 PG repeats|
|Additional Python client cases|4|13 discovered overall|
|Catalog and webhook|7|3 and 4|
|Recovery|10|5 SQLite and same 5 PG18|
|Memory guard and payload|13|6 Linux and 7 offline|
|Cell and controller|6|3 each with KVM enabled|
|Total|256|221 distinct, 35 additional database runs|

The full regression ran at 0bf409d from GitHub. The subsequent changes at f0353d8 affected package assembly, recovery rehearsal, UI locale, evidence and measurement scripts. Repeated affected package, browser and integration cases. This is cumulative evidence across those commits. A Linux-only memory case skipped on Windows, then passed in Ubuntu. It counts once on Linux. Independent repeats, study trials, negative controls, client and browser journeys are excluded. The four uncached Go probes passed after mutation controls. A temporary Windows localhost forwarding failure interrupted an Edge run. The repeat with a fresh WSL service passed without system changes.

## Additional commands

From the repository root on Windows with the Edge test dependencies installed, after staging the guest assets.

```powershell
python -B engineering/v4/check.py
python -B -m research.v4_sources
python -B -m unittest control.test_admin commercial.test_webhook
python -B -m unittest discover -s clients
python -B web/check_overview.py
python -B web/cross_vm.py --assets ../dev-assets
```

In Ubuntu with Node 24 in PATH and pinned dependencies staged per the V3 ledger.

```sh
VANDER_RECOVERY_LINUX=1 python3 -B -m unittest control.test_recovery
PYTHONPATH=../pgdeps VANDER_RECOVERY_PG=18 VANDER_RECOVERY_LINUX=1 pg_virtualenv -t -v 18 python3 -B -m unittest control.test_recovery
VANDER_CELL_ASSETS=../dev-assets python3 -B -m unittest runtime.upstream_memory_test lab.test_payload lab.test_cell control.test_microvm
python3 -B clients/firecracker_accept.py --assets ../dev-assets
python3 -B distribution/accept_vm.py --assets ../dev-assets
```

## Direct observations

The [four client traces](../../clients/testdata/firecracker.jsonl) show independent service/database pairs, expected summary 8 at sequence 1, identical prior result after RAM restore, then 3 at sequence 2. Guests left zero holds. The [40-trial study](performance.md) preserves additional raw observations. The [controller tests](../../control/test_microvm.py) check duplicate create, two simultaneous organizations, active SIGKILL, empty cgroup before waiver, two reopenings, original ticket, single waiver, no charge, refused missing fence, refund export and a rejected re-signed altered meter. The [recovery suite](../../control/test_recovery.py) exercises independent signature verification using a test signer and a delayed real Linux worker. These are different failure boundaries.

At f0353d8, 215 release members matched Git. The ZIP SHA-256 was 889d41566816058a128cc88d864afb4c673a1c4c79b92127a9f37b7281da5d08. The predecessor d0d7a3cd35e7673e6d58035a63fcee47e77a5343323cb6d6a38cb00f250402c3 differs by a CSS comment. Independent run observed seven readings and eight shadow microdollars for the first guest, then a fresh scoped key, exact historical receipt and another completed guest on the restored installation. Both managed homes were removed. Timings and shadow amounts vary. No production schema rollback or independent release signing authority was exercised.
