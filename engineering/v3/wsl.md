# Trusted Firecracker development profile · 1 January 2027

**Development pass for the fixed local guest. Production HOLD.** This supersedes the earlier device refusal. A fresh Ubuntu WSL2 process ran without root. KVM_GET_API_VERSION returned 12 and KVM_CREATE_VM returned a live descriptor which closed cleanly. Windows remains unchanged. The virtualized Linux host has 12 logical CPUs, SMT enabled, 7,802 MiB total, 7,076 MiB available at preflight. No cloud host or payment was used.

## Reproduce from a reviewed checkout

Use the Ubuntu WSL distribution as an ordinary user. Require cgroup v2, systemd user scopes, private storage, apt archives matching the pins, Python 3.11+, GCC with static libc and x86 Linux headers, gpgv, zstd, dpkg-deb and dash. No host module insertion, package installation, daemon, bridge, TAP, kernel change, jailer privileges or customer input. The three acquisition/compile stages trust the reviewed checkout, system archive keyring and local toolchain. Keep asset staging private. The test process copies and verifies each executable again on native Linux temporary storage.

```sh
python3 -B -m supply.dev_assets ../dev-assets
python3 -B -m supply.dev_modules ../dev-assets/modules
python3 -B -m unittest lab.test_smoke lab.test_account lab.test_series supply.test_dev_assets supply.test_dev_modules
systemd-run --user --scope -p Delegate=yes -- python3 -B -m unittest lab.test_scope
python3 -B -m lab.deadline
systemd-run --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s -- python3 -B -m lab.smoke ../dev-assets --vsock
python3 -B -m lab.series ../dev-assets ../vsock.json --count 10 --vsock
python3 -B engineering/v3/validate_lab.py
```

Use fresh destination paths. Omit --vsock explicitly for the separate serial-only profile. A failed vsock request never falls back. Development code is absent from the ordinary self-hosted bundle. Commands expect Ubuntu resolute-updates amd64 metadata with the exact packages still available. If the mirror retires a package, require a reviewed archived index and matching bytes or requalify updated pins. Never drop verification to use a different kernel.

[Release lock](../../supply/components.lock.json) binds Firecracker and jailer 1.19.0 archive and member hashes. Both executables reported their pinned versions. The VMM itself ran unprivileged with default syscall filters. The jailer was only version-checked. The GitHub digest shares an upstream trust domain with the download. No independent binary attestation. Ubuntu signed InRelease, Packages length and digest, package pin, extracted ELF and [module hashes](../../supply/dev_modules.py) were verified. Kernel 7.0.0-56-generic from linux-image and linux-modules 7.0.0-56.56. The three modules run only inside the disposable guest. No vendor binaries or Linux modules are redistributed here. Keep source and notices available under applicable terms before shipping any image.

## Boundary and observed lifecycle

One VMM at a time, one vCPU, 256 MiB RAM. Minimum 2 GiB available host RAM and 768 MiB free temporary space. Transient user scope with a supervisor leaf and a VMM leaf limited to one CPU equivalent, 1 GiB memory, zero swap and 64 tasks. Systemd terminates the scope at 60 seconds with a two-second stop timeout. The executable waits behind a one-byte gate until attached. A separate harmless orphan drill used three seconds and observed empty scope at 3.151 s on replay. This checks group cleanup, not hardware fencing. Abrupt machine or controller death may leave private temporary files. Treat those as sensitive and reconcile before reuse.

I/O was requested by systemd. The root and user.slice exposed io, the per-user slice and descendants did not. This process cannot delegate what its parent did not pass down. No hierarchy or unit files changed. There is no guest block device, internet access, shell, uploaded script or external service. Snapshots are private temporary files. The development profile does not validate block I/O throttling. A production administrator must qualify effective controller availability on an approved machine.

The [runner](../../lab/smoke.py) reuses the stock API contract, SO_PEERCRED socket checks and Vander's bounded readiness client. Fixed guest PID 1 emits a per-boot nonce and a monotonically increasing tick. The vsock variant accepts a bounded 64-hex PING from host CID 2 on port 5210. The host uses new challenges after boot, after in-place resume and after full snapshot load in a different VMM process. The paused cutoff and complete restored serial stream exclude stale ticks and guest reboot. The original VMM is reaped before restore. State and memory are hashed after shutdown and rechecked before load. The restored tick is compared with the saved counter, not with subsequent work discarded on the original branch. Reaping is by signal, not a graceful guest shutdown.

The [final clean replay](vsock-replay.json) at [2d7b2dd](https://github.com/TheHalfmoon/vander/commit/2d7b2ddc72014ef39f098cc1bf3b23b4765e1e19) yielded ticks 1 → 2 on the original and 2 → 3 on restore. Cold 1,172.676 ms, verified restore 302.478 ms. Three fresh replies took 2.111, 3.339 and 8.123 ms. All tasks reaped, zero final PIDs, no OOM, private VM files removed. The reserve of 140 shadow µUSD settled 11 and released 129. [Serial replay](serial-replay.json) is a separate earlier run.

## Measurements

|Cohort, ten completed pairs each|Cold ready p50 / p95|Snapshot p50 / p95|Verified restore p50 / p95|Peak MiB p95|Mean shadow µUSD|
|---|---:|---:|---:|---:|---:|
|[Serial 250 ms](serial-initial.json) · 22943c2|481 / 734|206 / 359|507 / 586|351.1|5.8|
|[Serial 50 ms](serial-final.json) · f547c7d|482 / 603|193 / 222|311 / 377|351.1|5.0|
|[Vsock 50 ms](vsock-final.json) · 19b37d3|731 / 1023|343 / 448|482 / 579|353.6|8.6|

Times in ms, nearest rank. For ten trials p95 and p99 both equal the maximum. Fixed order on a shared workstation with no matched-load controls. Cold includes starting the process and preparing the API after local artifact preparation. Verified restore starts after the first digest and includes the new VMM, second digest, load, resume, tick and optional challenge. Faster tick visibility explains much of the serial improvement. Vsock cold and restore p95 miss the 1,000 and 500 ms targets. No warm pool measurement. No density or service-level conclusion.

One [intermediate cohort](serial-rejected.json) stopped at its first failure. Diagnostic reruns revealed an API log inserted between bytes of a serial tick. Separating stderr alone failed too. A dedicated VMM log fixed it without accepting broken sequences. The three complete cohorts each passed 10/10. After the vsock cohort a deadline regression check was added and a clean replay performed. Standalone development probes and reruns are outside those cohort counts.

Periodic 100 ms samples plus explicit boundaries measure CPU, memory and PIDs. Peak is cumulative across both VMM processes in one leaf. The launcher changed from Python to a fixed dash gate. Maximum absolute cgroup CPU disagreement with child wait accounting fell from 2.783% to 0.210% for serial and measured 0.123% for vsock. Different accounting boundaries and shared kernel sources prevent independent meter certification. SQLite shadow pricing uses CPU, 256 MiB times sampled active intervals and allocated snapshot space times retained duration. It checks phase totals and terminal samples, rejects changed replays, waives uncertain charges after confirmed cleanup and keeps holds on unconfirmed stops while the database exists. The CLI database is disposable and sampling is in-process. No customer ledger, crash-durable supervisor, rolling credit enforcement or payment. Real operating costs require infrastructure, retry, support and utilization evidence.

**Release exclusions.** No privileged jailer, hostile code, customer volumes, routed network, signed physical enrollment, production watchdog or independent tenant-isolation test. Preserve the [physical cohort](../../docs/vander/bench.md) and [production trial](../../supply/trial.md). No change to HTTP runtime admission.
