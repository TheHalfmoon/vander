# W02 and W04 qualification evidence · 1 January 2027

**Production HOLD. Updated development evidence.** Fresh Ubuntu WSL2 KVM API 12, empty VM creation, delegated CPU/memory/PIDs, real Firecracker boot, verified RAM restore and host-to-guest vsock challenges passed. The lab directory and full engineering/v3/wsl.md record are in the source repository only. Ordinary Linux development commands still use namespaces. No customer workload, privileged jailer deployment or physical qualification.

The latest production preflight still rejects the physical profile, free memory, topology, effective delegation, deployed tools and enrollment. The VM host sees 7,802 MiB. SMT remains enabled. I/O is absent from the user scope. Firecracker and jailer 1.19.0 were staged privately and verified, with no global installation.

## Historical Windows and Ubuntu evidence before the KVM access change

The Windows processor query returned 8 physical cores and 12 logical processors. WSL listed Ubuntu running and docker-desktop stopped, both version 2. The Ubuntu qualification command again exited 2. It reported kernel 6.18.33.1-microsoft-standard-WSL2, 12 CPUs, 7802 MiB total, 7123 MiB available, 905 GiB root free, KVM errno 13, no writable delegation, and missing Firecracker and jailer. No privilege escalation, firmware changes, paid resources or guest starts. No authorized remote qualification target was supplied to this workstream.

Use an existing approved dedicated Linux machine matching the cohort below. Its operator must provision ordinary KVM access, delegated cgroup v2 limits, pinned Firecracker and jailer, a signed guest image, and independent watchdog and fencing services. KVM group membership alone cannot make this WSL machine eligible.

## Reproduce

From the checkout run these commands as the ordinary operator. Exit 2 on qualification is an intentional rejection. The test command is independent.

```sh
python3 -B -m runtime.qualification
python3 -B -m unittest -v runtime.test_coordinator runtime.test_firecracker runtime.test_runtime supply.origin_test
```

|Observed surface|Result|Consequence|
|---|---|---|
|Windows, 8 physical cores, 12 logical processors, hypervisor present|win32 AMD64, no Linux host interface, qualification exit 2|No native Firecracker path|
|Ubuntu WSL2, uid 1000, Python 3.14.4|6.18.33.1-microsoft-standard-WSL2 x86_64, i5-13420H, 12 allowed CPUs, 7802 MiB total, 7037 available at suite sampling, 905 GiB root free|Virtualized, insufficient resources, SMT-off check failed|
|Linux devices and controls|4 KiB pages, TUN available, virtualization flag visible, /dev/kvm open errno 13, API unknown, cgroup v2 controllers visible and root CPU counter monotone, no writable delegation candidate|No privileged retry. Root usage is never billable. Guest-visible microcode 0xffffffff cannot certify firmware|
|Alternatives|QEMU executable visible under Ubuntu, Firecracker and jailer absent from PATH. Docker default and desktop-linux contexts listed. No native QEMU, Multipass, VirtualBox or Vagrant command found on Windows PATH|No evidence of an authorized dedicated host. Software emulation and container contexts cannot qualify this KVM cohort|
|Test process|24 passed Ubuntu, 23 passed Windows Python 3.14.7 with Linux SO_PEERCRED test skipped|Includes synthetic inventory and grant failures, restart after lost ACK, stale boot, ambiguous owner, pause/resume, graceful stop, guest nonce and command refusal|

The hardware suite reads capabilities and compares an independently verified operator profile against boot, kernel and SKU. No verifier is installed. A positive checklist cannot open the transport. The 120 GiB visible-memory and 32 GiB free-root thresholds are coarse rejection filters. Verify actual dedicated 128 GiB inventory, physical core topology, microcode, storage mirror, controlled network, effective delegated limits and provider contract independently under the [cohort protocol](../docs/vander/bench.md).

The expanded suite passed 30 tests on Ubuntu and 29 on Windows with one Linux-only skip. Earlier sampling is retained above. The [release API import](firecracker/README.md) supersedes the earlier inspection-only status for Firecracker schema data.

## Source review and engineering decisions

- [E2B placement](https://github.com/e2b-dev/runtime/blob/c775685f83091842c5887ef5a14116efda6a157b/packages/api/internal/orchestrator/create_instance.go#L652) separates placement from host execution. [Nightona reconciliation](https://github.com/nightona-co/nightona/blob/3a0af2b34cf789ce5cb9385ef1d8b17cc65c977c/apps/api/src/sandbox/managers/sandbox.manager.ts#L1059) drives desired state. See the [existing trace registry](../docs/vander/sources.md). Keep placement external, journal one immutable identity before any PUT and require fresh host inventory before adoption. No upstream implementation copied.
- Reviewed stock Firecracker [API](https://github.com/firecracker-microvm/firecracker/blob/2877ca690fcb45557ec9322bd5cca36a5883d941/src/firecracker/swagger/firecracker.yaml), [actions parser](https://github.com/firecracker-microvm/firecracker/blob/2877ca690fcb45557ec9322bd5cca36a5883d941/src/firecracker/src/api_server/request/actions.rs) and [VMM dispatcher](https://github.com/firecracker-microvm/firecracker/blob/2877ca690fcb45557ec9322bd5cca36a5883d941/src/vmm/src/rpc_interface.rs). Configure machine, kernel, read-only root disk and vsock before InstanceStart. Expect HTTP 204 for changes. Pause is resident. SendCtrlAltDel is only a shutdown request. Always retain occupancy until independent durable fencing and explicit empty inventory.
- The [vsock multiplexer](https://github.com/firecracker-microvm/firecracker/blob/2877ca690fcb45557ec9322bd5cca36a5883d941/src/vmm/src/devices/virtio/vsock/unix/muxer.rs) acknowledges with its assigned local port. The guest protocol accepts one bounded nonce echo on port 5210 from host CID 2. This checks responsiveness only. No shell, network interface or arbitrary file transfer. Socketpair exercised framing. Subsequent lab validation exercised AF_VSOCK inside a real fixed guest before and after restore.
- The Linux socket test owns a temporary listener and replaces the mutation guard inside the test only. Production UnixAPI refuses every mutation. Host peer UID and PID checks assume private, operator-owned directory ancestry and cannot detect PID reuse alone. Synthetic tests supply inventory, grants and fence assertions. The SQLite journal is single-owner and local. It cannot provide a distributed lease, authoritative boot identity, independent stop proof or protection against rollback.

## Remaining acceptance and rollback

Require authenticated enrollment, signed images, jailer and cgroup provisioning, private socket ownership, independent grant watchdog and power fence before considering a separate release change. On authorized disposable hardware test the guest echo after cold start, lost reply, delayed start, supervisor crash, duplicate inventory, expiry and shutdown. Record host boot, epoch, first-attempt latency, orphan count, final process and cgroup evidence. Any mismatch quarantines the execution. Keep dispatch disabled, preserve the journal and request independent fencing. Never retry a claimed ID or downgrade a live VMM.
