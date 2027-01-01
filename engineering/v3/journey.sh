#!/bin/sh
set -eu
output=$(go test ./clients -run '^TestJourney$' -count=1 -v) || { echo "$output"; exit 1; }
echo "$output"
echo "$output" | grep -Fx '=== RUN   TestJourney' >/dev/null
echo "$output" | grep -F -- '--- PASS: TestJourney (' >/dev/null
if echo "$output" | grep -Eq 'SKIP|cached|no tests'; then exit 1; fi
