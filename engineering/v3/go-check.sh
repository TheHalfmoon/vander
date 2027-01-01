#!/bin/sh
# Run from repository root with Go and pg_virtualenv installed and psycopg available.
set -eu
unset PGUSER PGSERVICE PGDATABASE PGOPTIONS PGHOST PGHOSTADDR PGPASSWORD PGPORT
test "$(id -u)" -ne 0
export VANDER_GO_PG=18 GOENV=off GOPROXY=off GOTOOLCHAIN=local
exec pg_virtualenv -t -v 18 sh -ec '
    check_go() {
        output=$(go test "$1" -run "^$2$" -count=1 -v) || { echo "$output"; exit 1; }
        echo "$output"
        echo "$output" | grep -Fx "=== RUN   $2" >/dev/null
        echo "$output" | grep -F -- "--- PASS: $2 (" >/dev/null
        if echo "$output" | grep -Eq "SKIP|cached|no tests"; then exit 1; fi
    }
    check_go ./control TestOperation
    check_go ./control TestCap
    check_go ./ledger TestCap
'
