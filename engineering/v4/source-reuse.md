# V4 orchestration reuse

## What runs

Vander ports the ordinary-page branch of E2B Runtime memory placement into the trusted VM sidecar. [Cell.launch](../../lab/cell.py) calls [can_place](../../runtime/upstream_memory.py) before creating the Firecracker process on both cold start and snapshot restoration. It requests the full 1,024 MiB cgroup ceiling. This exceeds the 256 MiB guest allocation to reserve space for the monitor and snapshot work.

|Origin|Disposition|
|---|---|
|[E2B Runtime memory compatibility](https://github.com/e2b-dev/runtime/blob/c775685f83091842c5887ef5a14116efda6a157b/packages/api/internal/orchestrator/placement/memory_compatibility.go)|Ported the ordinary-request logic of MemoryAdmission, withinUsedMemoryLimit, withinMaxOvercommit and overcommitCapacityBytes from Go to Python. The adapter accounts for reserved hugepage pools, surplus pages borrowed from ordinary RAM, and pending allocations.|
|[E2B Runtime units](https://github.com/e2b-dev/runtime/blob/c775685f83091842c5887ef5a14116efda6a157b/packages/shared/pkg/units/units.go)|Preserved the upstream MiB conversion using a 20-bit shift.|
|[E2B memory tests](https://github.com/e2b-dev/runtime/blob/c775685f83091842c5887ef5a14116efda6a157b/packages/api/internal/orchestrator/placement/memory_compatibility_test.go#L230)|Adapted ordinary-page, pool exclusion, surplus, in-flight and exact-fit cases into [Python tests](../../runtime/upstream_memory_test.py).|
|[Nightona sandbox manager](https://github.com/nightona-co/nightona/blob/3a0af2b34cf789ce5cb9385ef1d8b17cc65c977c/apps/api/src/sandbox/managers/sandbox.manager.ts#L1059)|Inspected desired-state dispatch and conflict handling. [AGPL-3.0](https://github.com/nightona-co/nightona/blob/3a0af2b34cf789ce5cb9385ef1d8b17cc65c977c/LICENSE) and [Daytona derivative notices](https://github.com/nightona-co/nightona/blob/3a0af2b34cf789ce5cb9385ef1d8b17cc65c977c/NOTICE) apply. No code copied or executed.|
|[Firecracker API data](../../supply/firecracker/README.md)|Existing verified release contract and socket transport. The live lab uses an externally staged Firecracker binary. The jailer remains unused.|

The original E2B files are covered by the [upstream license](https://github.com/e2b-dev/runtime/blob/c775685f83091842c5887ef5a14116efda6a157b/LICENSE), Copyright 2023 FoundryLabs, Inc. Ship [the complete Apache-2.0 license](../../runtime/upstream_LICENSE) alongside both modified files. The pinned repository tree has no separate applicable NOTICE for those paths. The [source register](../../docs/vander/sources.md) and [earlier component analysis](../../docs/vander/rea.md) describe other candidates, including Kata, gVisor, Cloud Hypervisor and containerd. No additional orchestration systems were imported from that review.

## Limits of the port

The local adapter reads one Linux memory snapshot. The 90% ordinary-memory limit and 100% allocation limit are Vander defaults. Integer cross multiplication avoids floating-point boundary differences. Unknown metrics, inconsistent counters and mixed hugepage sizes deny launch. Live input represents one serialized cell. It has no cluster allocation feed, in-flight reservations from other controllers or host-wide lock. Parallel processes can observe the same capacity. Keep the independent cgroup limits and single-cell restriction. No E2B control service, feature flag backend, hugepage guest scheduling, network launcher or snapshot storage service is bundled.

## Verification and updates

From the source checkout, run `python3 -B -m research.v4_sources` with network access. It checks six pinned files against the Git tree and [recorded Git blob IDs and SHA-256 digests](../../research/v4_sources.json), including the shipped license. On an upstream update, review license and notice paths, compare the formulas and test vectors, then update pins and replay. The source inspection never runs remote code.

Run `python3 -B -m unittest runtime.upstream_memory_test lab.test_cell` for local checks. With separately staged assets on the authorized WSL machine, set `VANDER_CELL_ASSETS=../dev-assets` for the live guest. Nine tests passed, including the synthetic refusal before VMM creation and one real boot with two successive full snapshot restorations. The guest returned its earlier calculation after each restoration. This exercises the adapted decision inside the sidecar. No independent Go service or multi-host scheduler was benchmarked.
