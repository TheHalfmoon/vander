#!/bin/sh
# Unprivileged, isolated PostgreSQL 18 only. No service or persistent role changes.
set -eu
unset PGUSER PGSERVICE PGDATABASE PGOPTIONS PGHOST PGHOSTADDR PGPASSWORD PGPORT VANDER_TEST_DB
test "$(id -u)" -ne 0
exec pg_virtualenv -t -v 18 python3 -B -m control.pg_measure
