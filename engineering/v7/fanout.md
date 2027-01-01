# R051 · Sibling admission on a private Firecracker host

Use the ordinary firecracker-dev service with two workers and three slots. A paused parent with a starting or ready child may now authorize a second sibling. The extra reservation requires 2048 MiB of placement headroom. Each guest is still subject to its own boot checks. Quarantined and starting sessions consume capacity. The same SQLite transaction counts pending wakes before admitting another. Ordinary creation cannot borrow the third slot. The durable sleep implementation is excluded.

Parent mutation and explicit termination wait for starting children. Each restore uses lab/checkpoint.py to pin immutable state and RAM files until Firecracker loads a private mapping. Resume removes both checkpoint files. The workspace lasts until shutdown. Each sibling has a separate file namespace, grant, metering journal, guardian and receipt. This does not assert physical erasure, cross-host protection or simultaneous multi-tenant qualification.

    export VANDER_CELL_ASSETS=$(realpath ../dev-assets)
    python3 -B -m unittest -v lab.test_guardian control.test_microvm.Crash control.test_microvm.Journey.test_siblings control.test_microvm.Journey.test_fork control.test_microvm.Journey.test_orphan_branch

The sibling fixture refused an underfunded branch, preserved the first, restored the next with a distinct cap, denied overcommit, paused and woke a sibling, wrote 20 and 21 concurrently and retained parent result 7. Final balance held zero and the receipt archived successfully. The first test expected the entire active cell root to vanish prematurely. A separate fork stop timed out once. The guardian now retries transient controller disappearance within the existing deadline and still requires scope absence or an empty readback. The timeout cause remains unknown.

All three fork tests then passed. During host contention four preparation subprocesses on a Windows-mounted tree exceeded the 20-second build limit. All eleven tests passed in 26.772 seconds on the Linux temporary filesystem with the same limits. Keep the defences against ambiguous death. A denied reservation is distinct from losing a worker mid-restore. That failure still needs a dedicated drill.
