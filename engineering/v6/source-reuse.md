# Pin and reuse decisions

Run `python -B -m research.v6_sources` from the repository. All six entries in [the manifest](../../research/v6_sources.json) matched Git blob IDs and raw SHA-256. The previous [research replay](../../research/replay.py) remains separate. No imported upstream daemon was run.

|Source in manifest order|Decision and boundary|
|---|---|
|Nightona sandbox manager, autostopCheck|Use last activity and an exclusive transition. A durable queued job and the controller lock replace Redis for one host. A manually paused box never wakes implicitly.|
|Nightona proxy, StartProxy|Avoid query credentials. The local gateway binds authorization to a single preview and checks again before returning the buffered response. It does not carry general guest traffic.|
|Nightona snapshot executor|Registry pull, build and removal require image trust and GC. Keep the fixed verified guest and refuse general registry operations.|
|E2B Runtime sandbox_fork.go|Port the admission portion into [fork_fits](../../runtime/upstream_memory.py) with attribution and the [Apache terms](../../runtime/upstream_LICENSE). Test default one, 100 cap, occupied parent, parked and malformed limits. The API admits one child from a paused parent, with an additional transactional occupancy check. No distributed scheduler copied.|
|E2B sandbox snapshot, WaitMemorySealed|Verify the local paired files before accepting a checkpoint. A partial snapshot cannot be treated as durable off-host state.|
|E2B tcpfirewall, OnNetworkRelease|Network limiter state must expire with lifecycle identity. Current verified path has no guest NIC. A local preview cannot establish this property for egress.|

Nightona was inspected for behavior only. No AGPL implementation entered the distributable bundle in this change. Keep prior license and source-offer gates. The extra SDK exercise has its own pins and is outside the shipped runtime.
