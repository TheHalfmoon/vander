#!/bin/sh
# Run from an independent Linux checkout using an ordinary development user.
set -eu
: "${VANDER_ARCHIVE:?Ubuntu signed cache}"
: "${VANDER_SOURCE_CACHE:?source cache}"
: "${VANDER_CELL_ASSETS:?development assets}"
export PYTHONDONTWRITEBYTECODE=1
export VANDER_LINK_CACHE="$VANDER_SOURCE_CACHE" VANDER_LINK_ASSETS="$VANDER_CELL_ASSETS" VANDER_PG_GRANTS=18
: "${VANDER_FLEET_PREVIOUS:?verified c9cef95 package}"
: "${VANDER_SDK_CACHE:?pinned V7 SDK cache}"
python3 -B engineering/v8/check.py
python3 -B engineering/v8/packages.py
python3 -B engineering/v8/performance.py
pg_virtualenv -t -v 18 python3 -B -m unittest -v engineering.v8.test_meter_loss
VANDER_RECOVERY_PG=18 VANDER_RECOVERY_LINUX=1 pg_virtualenv -t -v 18 python3 -B -m unittest control.test_recovery control.test_witness
python3 -B -m unittest supply.test_notice_audit supply.test_ubuntu_archive supply.test_link_audit supply.test_provenance supply.test_readiness supply.origin_test distribution.test_release distribution.test_deletion
pg_virtualenv -t -v 18 python3 -B -m unittest control.test_pg_grants
python3 -B -m unittest control.test_grants control.test_wire runner.test_worker control.test_service
python3 -B -m unittest control.test_resource_intervals control.test_intervals commercial.test_reconcile control.test_vault control.test_custody runtime.jailer_test runtime.test_coordinator runtime.test_firecracker
python3 -B -m unittest control.test_ledger_scan control.test_incidents control.test_sleep edge.test_guest_network edge.test_stream
systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m edge.guest_grant
python3 -B -m unittest -v control.test_wake_recovery control.test_sibling_loss control.test_microvm.Journey.test_fork control.test_microvm.Journey.test_siblings control.test_microvm.Journey.test_restore_loss
systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m control.resource_intervals "$VANDER_CELL_ASSETS"
python3 -B -m control.resource_intervals "$VANDER_CELL_ASSETS" --http
systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m runtime.jailer --delegated-drill
VANDER_NODE_GUEST=1 VANDER_CATALOG_TEST=1 python3 -B -m unittest -v lab.test_node_guest builds.test_catalog clients.test_catalog_guest
VANDER_VOLUME_TEST=1 VANDER_GUEST_VOLUME=1 python3 -B -m unittest builds.test_guest_volume builds.test_volume
python3 -B -m unittest runtime.test_guest_dispatch runtime.test_placement runtime.test_coordinator
python3 -B -m unittest runtime.test_fleet_install runtime.test_deploy supply.test_patch_session
python3 -B -m unittest distribution.test_domain byoc.test_rehearsal byoc.test_provider byoc.test_operator enterprise.test_provider
python3 -B -m unittest commercial.test_adapter commercial.test_handoff commercial.test_reconcile commercial.test_webhook commercial.test_stripe_sandbox
export VANDER_GUEST_CAPTURE=1
systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m unittest interactive.test_enrolled.Enrolled.test_guest
export VANDER_TAKEOVER=1
systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m unittest -v interactive.test_takeover
python3 -B -m migration.sdk_live "$VANDER_SDK_CACHE" --assets "$VANDER_CELL_ASSETS" --guest-wire
python3 -B -m unittest migration.test_sdk migration.test_sdk_live migration.test_adapter
python3 -B -m migration.sdk_check "$VANDER_SDK_CACHE"
VANDER_PTY_EXPIRY=1 python3 -B -m unittest control.test_pty distribution.test_cell enterprise.test_oidc
node --test clients/sdk.test.ts clients/terminal.test.ts interactive/session.test.ts
set --
if [ -n "${VANDER_EDGE_PYTHON:-}" ]; then
    set -- --edge-python "$VANDER_EDGE_PYTHON"
else
    echo "SKIP shared Windows Edge + Node inspection (set VANDER_EDGE_PYTHON)"
fi
python3 -B distribution/accept_vm.py "$@" --assets "$VANDER_CELL_ASSETS" --extended --desktop --previous "$VANDER_FLEET_PREVIOUS" --previous-digest 11d8927b43a4bf0458418c4dd14a37fc7861cd1e8fefbdaeb44bdd0f626f90e1
