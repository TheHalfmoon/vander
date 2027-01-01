$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
python -B docs/vander/verify.py
python -B docs/vander/corruption.py
python -B -m unittest control.test_replica control.test_wire enterprise.test_oidc enterprise.test_provider migration.test_sdk migration.test_adapter distribution.test_release
node --test clients/sdk.test.ts
wsl -d Ubuntu --exec python3 -B -m migration.sdk_check ../sdk6
wsl -d Ubuntu --exec python3 -B distribution/accept_vm.py --assets ../dev-assets
wsl -d Ubuntu --exec env VANDER_PTY_EXPIRY=1 python3 -B -m unittest runner.test_worker control.test_pty
wsl -d Ubuntu --exec env PYTHONPATH=../pgdeps pg_virtualenv -t -v 18 python3 -B engineering/v6/pg_crash.py
Write-Output CLEAN-PASS
