#!/bin/sh
# From a private clean Git clone. Explicit opt-in, real local microVMs and offline fixtures.
set -eu
test "$(id -u)" != 0
test "$#" = 2 || { echo 'usage: sh engineering/v7/replay.sh ASSETS SDK_CACHE' >&2; exit 2; }
test -z "$(git status --porcelain --ignored)" || { echo 'clean tree required' >&2; exit 2; }
export VANDER_CELL_ASSETS="$(realpath "$1")"
cache=$(realpath "$2")
test -d "$VANDER_CELL_ASSETS"
test -d "$cache"
export VANDER_VOLUME_TEST=1 VANDER_CATALOG_TEST=1
export PYTHONDONTWRITEBYTECODE=1
git rev-parse HEAD
python3 -B docs/vander/verify.py
python3 -B docs/vander/corruption.py
python3 -B engineering/v7/check.py
python3 -B engineering/v7/performance.py
python3 -B -m unittest -v distribution.test_deletion distribution.test_release supply.test_readiness \
  qualification.test_run_capture control.test_wire control.test_terminal runner.test_worker \
  builds.test_volume builds.test_catalog builds.test_policy commercial.test_adapter commercial.test_webhook \
  commercial.test_handoff interactive.test_recording interactive.test_session runtime.test_capabilities \
  runtime.test_coordinator runtime.test_placement runtime.test_deploy byoc.test_provider byoc.test_operator \
  enterprise.test_provider migration.test_adapter migration.test_sdk migration.test_sdk_live
python3 -B engineering/v7/terminal.py
python3 -B engineering/v7/terminal.py --assets "$VANDER_CELL_ASSETS"
node --test clients/sdk.test.ts clients/terminal.test.ts interactive/session.test.ts
python3 -B -m migration.sdk_live "$cache" --assets "$VANDER_CELL_ASSETS"
python3 -B -m unittest -v lab.test_guardian control.test_microvm.Crash \
  control.test_microvm.Journey.test_guest_tty control.test_microvm.Journey.test_siblings control.test_microvm.Journey.test_restore_loss \
  control.test_microvm.Journey.test_fork control.test_microvm.Journey.test_orphan_branch \
  control.test_incidents edge.test_stream edge.test_vm_gateway
python3 -B distribution/accept_vm.py --desktop --assets "$VANDER_CELL_ASSETS"
test -z "$(git status --porcelain --ignored)"
echo 'Private replay finished. Production HOLD.'
