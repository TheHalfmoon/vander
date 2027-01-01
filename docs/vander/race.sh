#!/bin/sh
# Invoke as a regular user. Only a freshly initialized local test cluster is used.
set -eu
unset PGHOST PGHOSTADDR PGUSER PGPORT PGDATABASE PGSERVICE PGOPTIONS
export PATH="/usr/lib/postgresql/18/bin:$PATH"
cd "$(dirname "$0")"
test "$(id -u)" -ne 0
command -v initdb >/dev/null
umask 077
d=$(mktemp -d /tmp/vander-race.XXXXXXXX)
echo "Owned disposable fixture $d"
export PGHOST="$d" PGDATABASE=postgres PGPORT=55467
initdb -D "$d/data" --no-locale --encoding=UTF8 --auth-local=trust --auth-host=reject > "$d/init"
pg_ctl -D "$d/data" -o "-k $d -c listen_addresses='' -c shared_buffers=16MB -c max_connections=50" -l "$d/log" -w start
trap 'pg_ctl -D "$d/data" -m fast -w stop' EXIT
query() { psql -X -v ON_ERROR_STOP=1 -qAt "$@"; }
query -f race.sql
query -c 'BEGIN; SELECT reserve_fixture(999,100); ROLLBACK;'
seq 1 64 | xargs -P 16 -I@ psql -XqAt -v ON_ERROR_STOP=1 -c "SELECT reserve_fixture(@,10)" > "$d/results"
test "$(grep -cx t "$d/results")" -eq 10
test "$(grep -cx f "$d/results")" -eq 54
test "$(query -c 'SELECT count(*) FROM limits_fixture WHERE held=100 AND spent=0')" = 6
query -c 'SELECT k FROM holds_fixture' > "$d/keys"
cat "$d/keys" "$d/keys" | xargs -P 12 -I@ psql -XqAt -v ON_ERROR_STOP=1 -c "SELECT reserve_fixture(@,10); SELECT settle_fixture(@,13)" > "$d/replays"
test "$(query -c 'SELECT sum(debit) FROM journal_fixture')" = 100
test "$(query -c 'SELECT count(*) FROM limits_fixture WHERE held=0 AND spent=100')" = 6
test "$(query -c 'SELECT reserve_fixture(1000,1)')" = f
echo 'PASS 64 requests / 16 clients, 10 admitted, 54 denied, 20 settlements, 100 charged, 30 absorbed. Remove printed fixture after evidence retention.'
