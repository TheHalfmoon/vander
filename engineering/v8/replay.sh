#!/bin/sh
# Run from an independent Linux checkout using an ordinary development user.
set -eu
: "${VANDER_ARCHIVE:?Ubuntu signed cache}"
: "${VANDER_SOURCE_CACHE:?source cache}"
: "${VANDER_CELL_ASSETS:?development assets}"
export PYTHONDONTWRITEBYTECODE=1
export VANDER_LINK_CACHE="$VANDER_SOURCE_CACHE" VANDER_LINK_ASSETS="$VANDER_CELL_ASSETS" VANDER_PG_GRANTS=18
python3 -B engineering/v8/check.py
python3 -B -m unittest supply.test_notice_audit supply.test_ubuntu_archive supply.test_link_audit supply.test_provenance supply.test_readiness supply.origin_test distribution.test_release distribution.test_deletion
pg_virtualenv -t -v 18 python3 -B -m unittest control.test_pg_grants
python3 -B -m unittest control.test_grants control.test_wire runner.test_worker control.test_service
python3 -B -m unittest control.test_resource_intervals control.test_intervals commercial.test_reconcile control.test_vault control.test_custody runtime.jailer_test runtime.test_coordinator runtime.test_firecracker
python3 -B -m unittest control.test_ledger_scan control.test_incidents control.test_sleep edge.test_guest_network edge.test_stream
systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m edge.guest_grant
python3 -B -m unittest -v control.test_wake_recovery control.test_sleep control.test_microvm.Journey.test_fork control.test_microvm.Journey.test_siblings control.test_microvm.Journey.test_restore_loss
systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m control.resource_intervals "$VANDER_CELL_ASSETS"
python3 -B -m control.resource_intervals "$VANDER_CELL_ASSETS" --http
systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m runtime.jailer --delegated-drill
