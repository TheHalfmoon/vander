# R069 · Guest admission

Both `Scheduler.submit` and `Coordinator.place` accept the same keyword argument.

```python
requirements = dict(guest_os="linux", arch="x86_64", vcpus=2, memory_mib=4096, gpus=0)
scheduler.submit(job, tenant, image_sha256, requirements=requirements)
```

Omission selects the original fixed CPU profile. Explicit null, incomplete or
extra fields, other operating systems, GPU requests and unrecognized shapes
fail before queue insertion, allocation or idempotent replay. Only one shape
is admissible, so the existing image digest identifies the profile throughout
queueing, recovery and matching against primary and spare hosts. Before enabling
a second shape, persist its identity across those transitions and bind it to
enrollment and launch evidence. A digest alone cannot establish guest OS.
The independent enrollment verifier must approve the image for the Linux profile.

Enrollment checks the reported OS and architecture when present. Legacy reports
still require the signed Linux and architecture checks. The optional signed
`capabilities` object must match the complete shape above. Optional
`physical_gpus` records hardware inventory only. Allocatable GPUs always equal
zero. Both paths enforce 16 available CPUs and 122880 MiB host memory at
enrollment and when selecting hosts. Existing qualification, freshness,
fencing, quota and spare requirements remain in force. During upgrade, let old
heartbeats expire before enabling placement so all workers undergo the new checks.

Run `python -B -m unittest runtime.test_capabilities runtime.test_coordinator runtime.test_placement`.
Synthetic evidence covers rejection, image matching, replay and spare capacity.
No host or guest was qualified. GPU, Windows, macOS, regional expansion and
expanded console scope remain deferred under [W18](../../docs/vander/orders.md).
