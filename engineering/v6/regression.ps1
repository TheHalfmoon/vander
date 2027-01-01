$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
python -B docs/vander/verify.py
python -B engineering/v3/check.py
python -B -m unittest control.test_admin commercial.test_webhook
wsl -d Ubuntu --exec env VANDER_RECOVERY_LINUX=1 python3 -B -m unittest control.test_recovery
wsl -d Ubuntu --exec env PYTHONPATH=../pgdeps VANDER_RECOVERY_PG=18 VANDER_RECOVERY_LINUX=1 pg_virtualenv -t -v 18 python3 -B -m unittest control.test_recovery
python -B engineering/v3/validate_lab.py
wsl -d Ubuntu --exec python3 -B -m unittest lab.test_account lab.test_smoke lab.test_series supply.test_dev_assets supply.test_dev_modules
wsl -d Ubuntu --exec systemd-run --user --scope -p Delegate=yes -- python3 -B -m unittest lab.test_scope
python -X utf8 -B research/replay.py
python -X utf8 -B distribution/test_cell.py
node --test interactive/session.test.ts

python -B docs/vander/corruption.py
python -B -m unittest control.test_service control.test_operator edge.test_policy enterprise.test_bridge runtime.test_runtime supply.origin_test builds.test_policy interactive.test_session economics.test_optimize distribution.test_release migration.test_adapter commercial.test_adapter snapshots.test_store control.test_team byoc.test_operator commercial.test_handoff
python -B -m unittest discover -s clients
node --test clients/sdk.test.ts
python -X utf8 -B -m control.accept --ui
python -X utf8 -B -m interactive.browser_check
python -X utf8 -B -m interactive.live_check
wsl -d Ubuntu --exec env PYTHONPATH=../pgdeps sh control/postgres.sh
wsl -d Ubuntu --exec env PYTHONPATH=../pgdeps sh control/pg_measure.sh
wsl -d Ubuntu --exec env PYTHONPATH=../pgdeps VANDER_REUSE_TEST=1 sh control/pg_measure.sh
wsl -d Ubuntu --exec python3 -B -m unittest runtime.test_coordinator runtime.test_firecracker runner.test_worker control.test_measured
wsl -d Ubuntu --exec env PYTHONPATH=../pgdeps VANDER_POOL_TEST=1 sh control/pg_measure.sh

python -X utf8 -B -m control.cross
wsl -d Ubuntu --exec python3 -B -m control.bench_linux |ForEach-Object {$_.Substring(0,[Math]::Min(55,$_.Length))}


python -B -m unittest control.test_wire control.test_replica enterprise.test_oidc enterprise.test_provider edge.test_gateway
python -B -m research.v6_sources
wsl -d Ubuntu --exec env VANDER_XVFB_TEST=1 VANDER_CELL_ASSETS=../dev-assets python3 -B -m unittest runtime.upstream_memory_test lab.test_payload lab.test_cell lab.test_template lab.test_pre_stage control.test_microvm edge.test_vm_gateway interactive.test_desktop runtime.jailer_test
wsl -d Ubuntu --exec env PYTHONPATH=../pgdeps pg_virtualenv -t -v 18 python3 -B engineering/v5/rollback.py ../base
wsl -d Ubuntu --exec env PYTHONPATH=../pgdeps pg_virtualenv -t -v 18 python3 -B engineering/v6/pg_cutover.py ../base
wsl -d Ubuntu --exec env PYTHONPATH=../pgdeps pg_virtualenv -t -v 18 python3 -B engineering/v6/pg_crash.py
python -B web/check_overview.py --screenshots ../views
python -B web/cross_vm.py --assets ../dev-assets
wsl -d Ubuntu --exec python3 -B distribution/accept_vm.py --assets ../dev-assets
wsl -d Ubuntu --exec sh -ec 'export PATH="$HOME/.nvm/versions/node/v24.15.0/bin:/usr/bin:/bin";python3 -B clients/firecracker_accept.py --assets ../dev-assets'
wsl -d Ubuntu --exec sh -ec 'here=$(pwd); d=$(mktemp -d /tmp/vander6-go-XXXXXXXX); echo "$d"; cd "$d"; apt-get download golang-1.26-go golang-1.26-src; for f in *.deb; do dpkg-deb -x "$f" .; done; cd "$here"; export PATH=$d/usr/lib/go-1.26/bin:$HOME/.nvm/versions/node/v24.15.0/bin:/usr/bin:/bin GOCACHE=$d/gocache GOENV=off GOPROXY=off GOTOOLCHAIN=local PYTHONPATH=../pgdeps; go version; export VANDER_CELL_ASSETS=../dev-assets; python3 -B engineering/v6/guest_checks.py; python3 -B engineering/v3/mutation.py; sh engineering/v3/go-check.sh; sh engineering/v3/journey.sh; export PYTHONPATH=$(realpath ../pgdeps); sh ledger/go-check.sh; sh docs/vander/race.sh'
Write-Output ALL-DONE
