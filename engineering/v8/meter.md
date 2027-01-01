# R036 Â· Trusted single-epoch resource sampling

**Development only.** This is shadow reconciliation. Existing posted charges remain unchanged. Use a clean Linux checkout on private native storage and the reviewed assets. Run as an ordinary user.

    python3 -B -m unittest -v control.test_resource_intervals
    systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m control.resource_intervals "$VANDER_CELL_ASSETS"
    python3 -B -m control.resource_intervals "$VANDER_CELL_ASSETS" --http

The first drill uses the real delegated Cell. The second wraps MicroVM.drive in a dedicated one-sandbox controller and uses the Python client over loopback HTTP. Both boot a trusted guest, compute a JSON summary, pause and retain a snapshot, resume, verify state and stop. The HTTP drill additionally checks the stored statement against the controller's closed epoch and verifies zero remaining holds. The sampler only reads host-owned paths. No guest receives a signing key. Keep the supervisor, its private directory and cgroup outside worker control.

## Measurement and reconciliation

The operator authorizes a task, box, boot identity, unique epoch and maximum shadow amount. The monitor reads aggregate memory.current and cumulative cpu.stat usage_usec for the VM cgroup, logical UTF-8 bytes from controller storage and logical sizes of the two snapshot files. It samples at 100 ms plus observation and commit overhead. The direct drill uses one known input file. The HTTP path takes its last CPU reading from the existing trusted stop response because the cgroup is removed before the response returns. The terminal point follows a zero PID and empty snapshot check. CPU agreement with the existing meter checks continuity on a shared source. It does not establish independent accuracy.

Each interval uses the last observed memory and logical byte counts multiplied by monotonic elapsed nanoseconds. Spikes and file transitions between samples can be missed. The signed sequence rejects negative deltas, repeated timestamps, gaps above one second, windows above 60 seconds and more than 768 records. Price conversion uses integer arithmetic with a single final truncation. Costs above the authorized grant stop posting. A different accounting key signs one posting in the witness transaction. Retain the receipt independently before relying on it.

Use fresh private databases per epoch. Meter.append signs each point with Ed25519 and synchronously replicates the chain to a separate SQLite witness. Stop on a write failure. Reopening Meter validates both chains and permits exactly one pending tail to be delivered after an interrupted commit. Do not replay the workload. An incomplete chain or divergent history must be investigated under the ordinary fencing policy. settle can be retried after losing a response. verify checks both databases, pinned public keys and retained receipt. reconcile compares the result to a single-epoch archived service statement and reports differences without charging, waiving or issuing credits. It rejects replaced boot histories.

## Results and limits

Ten fault and accounting cases passed on Windows and WSL, including abrupt process exit between commits, concurrent posting, stale writers, missing intervals, changed payloads, reading the wrong epoch and exceeding a grant. The statement comparison unit test uses a synthetic archive. The HTTP drill used actual archived evidence.

|WSL drill|Samples|Elapsed ns|CPU Âµs|Snapshot byte-ns|Posted / shadow ÂµUSD|
|---|---:|---:|---:|---:|---:|
|Direct cell|33|3188752414|2047008|328921077799355529|n/a / 15|
|HTTP|22|2149384939|685176|302447599655603638|5 / 5|
|HTTP repeat|27|2741168824|854812|418246446249397446|6 / 7|

Both HTTP runs reported zero CPU difference. The shadow estimate for the repeat was one micro-USD higher. The existing formula reserves 256 MiB while running and rounds stored MiB at lifecycle boundaries. The new observation model measures actual cgroup memory and samples retention and file size. Do not use these runs to claim a one-percent error bound. The test stores are disposable, under one administrative domain. Restoring both together without an external receipt can roll back history. Independent witness infrastructure and durability, default service-wide use across epochs, coordinated customer journal recovery and independent hardware reference measurement remain open.

## Independent review corrections

New Firecracker statements commit each box's epoch and boot in the authenticated vm_bindings map. The historical statement verifier still accepts an authentic earlier format. Resource comparison requires a matching entry in the archive, signed posting and live session. Missing bindings, changed sessions and multi-epoch restart histories are rejected. Never fill a missing historical binding from a current database row. The regression keeps the authenticated revision fixed while replacing both the session and its signed meter chain.

The writer derives the first monotonic timestamp from authenticated history on reopen. It checks elapsed time before either database insert. Closure exactly at 60 seconds is allowed. A one-nanosecond overrun leaves both tips unchanged. On expiry stop and fence the guest through the supervisor, preserve the open chain and hold for reconciliation. Do not adjust timestamps or replay the workload.

After the corrections, 12 resource tests passed on Windows and WSL, including both review reproductions. The WSL resource, legacy interval and commercial reconciliation suites passed 25 tests combined. The live guest terminal regression also passed. Direct replay recorded 18 points and 684046 µs of CPU, identical to the stop observation. HTTP replay recorded 24 points, 739426 µs of CPU and zero CPU difference. The archived charge was 5 micro-USD and the shadow estimate was 6.
