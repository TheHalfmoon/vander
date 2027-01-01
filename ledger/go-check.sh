#!/bin/sh
# Run from the repository root. Synthetic disposable PG18 only.
set -eu
unset PGUSER PGSERVICE PGDATABASE PGOPTIONS PGHOST PGHOSTADDR PGPASSWORD PGPORT
test "$(id -u)" -ne 0
export VANDER_GO_PG=18 GOENV=off GOPROXY=off GOTOOLCHAIN=local
exec pg_virtualenv -t -v 18 python3 -B ledger/check_go.py
