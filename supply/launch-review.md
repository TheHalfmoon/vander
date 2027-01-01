# Runtime qualification record

1 January 2027 · status HOLD for customer execution. A fixed trusted WSL2 microVM development trial is recorded in the repository under engineering/v3/wsl.md. The modules in runtime/ are independent lab components. They are intentionally disconnected from the HTTP control plane. No guest image, stock virtual machine monitor (VMM), jailer or executable upstream runtime is bundled. V3 includes the Firecracker schema subset and its license and notice in supply/firecracker.

## W01 · provenance

The upstream repo for the E2B custom VMM returned HTTP 404 for the authorized identity. Neither a binary checksum nor the stock Apache license establishes the missing custom-build chain. Following the [reversal criteria](../docs/vander/architecture.md), stock Firecracker with jailer is the current qualification candidate. The [existing registry](../docs/vander/sources.md) covers other alternatives. No port of another VMM or privileged parser is warranted.

The [lock](components.lock.json) records stock v1.19.0 x86_64, release source commit and SHA-256 digests. `python -B -m supply.origin` retrieves the [archive](https://github.com/firecracker-microvm/firecracker/releases/tag/v1.19.0) only on explicit invocation. It compares the exact 7,848,623-byte archive with the observed GitHub asset digest, then checks the VMM, jailer, LICENSE, NOTICE, THIRD-PARTY and API spec in memory. This check passed. LICENSE and NOTICE also matched their source tree bytes. Upstream release metadata and download share a trust domain. Signature, reproducible source mapping, dependency SBOM, kernel, guest image and package rights remain open. Never install from this check alone.

|Pinned call surface|Evidence and boundary|
|---|---|
|Direct start and builders|[parse_put_actions and its test](https://github.com/firecracker-microvm/firecracker/blob/2877ca690fcb45557ec9322bd5cca36a5883d941/src/firecracker/src/api_server/request/actions.rs) dispatch InstanceStart to StartMicroVm. No upstream Vander hold check. No start or build transport exposed.|
|Configuration|[parse_put_machine_config](https://github.com/firecracker-microvm/firecracker/blob/2877ca690fcb45557ec9322bd5cca36a5883d941/src/firecracker/src/api_server/request/machine_configuration.rs) updates VM shape. Local cold_config emits a networkless read-only root candidate only. Inspect is an operator-only Unix-socket GET, never route its argument from users.|
|Resume and restore|[parse_patch_vm_state and parse_put_snapshot_load](https://github.com/firecracker-microvm/firecracker/blob/2877ca690fcb45557ec9322bd5cca36a5883d941/src/firecracker/src/api_server/request/snapshot.rs) dispatch Resume or LoadSnapshot. Neither is exposed. No memory snapshot or compatibility evidence.|
|Implicit wake and preview|No gateway route to VMM. Keep the API socket in a private supervisor namespace, disable any direct client or implicit wake, verify every resume against an independent host challenge.|
|Telemetry, brands and updates|No upstream listener, callback or external export on default path. Validate the exact binary with network capture before any boot qualification. Keep Vander names distinct, preserve relevant Apache and third-party notices if separately distributed. Re-pin archive and source as a pair, regenerate inventory, canary and drain before rollback. Never restore a snapshot on an unqualified version.|

## W02 · preflight and remaining entry gates

Run `python3 -B -m runtime.host` as the intended unprivileged operator on a disposable authorized x86_64 Linux host. Exit 2 blocks entry, zero only indicates the local probe found no missing capability in its checklist. Record provider permission, maintenance agreement, kernel and microcode, effective storage, per-core topology, controller delegation and signed profile separately. Compare against [qualification protocol](../docs/vander/bench.md). A writable cgroup control file does not prove delegation. Never grant new privileges to clear this test.

Observed Linux WSL2, 4096-byte pages, 7085 MiB available at sampling, no writable delegation candidate, KVM access denied (errno 13), SMT-off check failed, TUN accessible. No VM launch. The root cgroup cpu.stat usage counter read twice without regression. Root counters must never be billed to a sandbox.

## W04, W06 and W14 · component scope

Run `python -B -m unittest -v runtime.test_runtime supply.origin_test` from repository root. Observed 16/16 passing on Python 3.14 Windows and Linux WSL2, no skips. Tests include ambiguous identity quarantine, replay, recorded samples across reopen, late and missing meter, monotonic-clock regression, lost expiry ticks, drain, quota and reserve checks. The same tests must run before enabling any new release path.

- W04 now has a typed lifecycle, single-owner claim journal and guest no-op protocol. See [qualification evidence](hardware.md) for current results. Independent enrollment, jail, signed grants and live execution remain absent. An unknown execution requires independent fencing and operator review.
- W06 reads cpu.stat and records cumulative CPU and allocated memory-time into a local SQLite WAL with FULL synchronization. A thread timer invokes a caller-supplied positive-stop callback even if no sample arrives. One active grant per window. Reopen refuses a higher epoch while an old grant remains unfenced. No contiguous renewals, signing, remote settlement, independent process, power fence or bounded real-world timing guarantee yet. The timer and Python process share failure modes. No dispatch is allowed. Never reuse a stale WAL or treat crash recovery as proof of death.
- W14 implements in-memory single-writer placement with revision checks, fixed shape, per-tenant FIFO round robin, two active leases per tenant, worker drains, hard memory limits and a reserved spare. Host counts are assumed to be approved physical cores. Authorization, distributed locks, healthy-host attestation, automatic migration, persistent queue, multi-host recovery and actual density measurements remain open. Quarantine on missing evidence.
- Rollback keeps launch disabled and retains the original lock and WAL for reconciliation. Do not downgrade a running VMM. Re-establish independent approval before any physical qualification.
