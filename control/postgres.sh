#!/bin/sh
# From checkout root. New private PostgreSQL cluster only, using Debian postgresql-common.
set -eu
unset PGUSER PGSERVICE PGDATABASE PGOPTIONS PGHOST PGHOSTADDR PGPASSWORD PGPORT
test "$(id -u)" -ne 0
export VANDER_TEST_DB='postgresql:///postgres'
exec pg_virtualenv -t -v 18 python3 -B -m unittest -v control.test_service
