#!/bin/sh
# Run from repository root with Go and pg_virtualenv installed and psycopg available.
set -eu
unset PGUSER PGSERVICE PGDATABASE PGOPTIONS PGHOST PGHOSTADDR PGPASSWORD PGPORT
test "$(id -u)" -ne 0
export VANDER_GO_PG=18 GOENV=off GOPROXY=off GOTOOLCHAIN=local
exec pg_virtualenv -t -v 18 sh -ec '
    go test ./control -run TestOperation -count=1 -v
    go test ./control ./ledger -run TestCap -count=1 -v
'
