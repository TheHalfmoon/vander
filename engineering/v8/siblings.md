# R051 · Sibling cancellation and disposal

Use the [same unprivileged host and private development assets](wake.md) as
the wake recovery tests. Allow two concurrent running microVMs plus one
parked parent. These [regressions](../../control/test_sibling_loss.py) use
actual Firecracker, authenticated HTTP clients and a temporary SQLite cell.

    export VANDER_CELL_ASSETS=/absolute/path/to/assets
    python3 -B -m unittest -v control.test_sibling_loss

The two new cases passed in 9.425 seconds in Ubuntu WSL2. The first
preboot run reproduced a lost cancellation reason. After an initially
unavailable fence, recovery had changed the child to QUARANTINE and
reported VM_INTERRUPTED. The [controller](../../control/microvm.py) now
identifies the outstanding child create operation across that transition.

## Preboot cancellation

The test holds the child guardian claim response, cancels the fork and
temporarily makes fence verification unavailable. The cell sends no boot
command to the cancelled child. While quarantined its ticket stays pending
and its 600-unit reservation remains held. After enabling real receipt and
scope verification, recovery reports CANCELLED and releases only that
child's hold. The parent remains paused and funded.

## Concurrent restore and disposal

Two controller workers synchronize before sending their boot requests.
Both actual guest responses show live tasks. The fixture delays the
controller commits and checks three distinct private roots. Neither child
retains state or memory filenames. Both original checkpoint files have
link count one. The cancellation point is after the guest load and before
the controller acknowledges readiness. The separate [R037 interruption](wake.md)
closes a guardian pipe earlier, with a VMM running and no reply available.

The read-only key cannot cancel. The stop-authorized caller repeats the
same idempotency key and receives the same pending response. The fixture
holds guardian shutdown open while the first sibling returns the inherited
result. The parent cannot resume and the task retains 1,800 units. After
shutdown the cancelled child's authenticated fence verifies, its workspace
and copied file rows disappear and its full 600 units are released once.
The interrupted launch is waived. No successful VM journal debit is issued
for that attempt. Host work before cancellation remains a provider cost.

The replacement reads the original result. Concurrent writes produce sums
21 and 22. Stopping the survivor removes its root and leaves 1,200 units
held. Resuming the parent returns 11 and the replacement still returns 22.
The test verifies all four final fences, the per-box caps, one VM settlement
per completed guest, no copied file rows, no parent directory, no remaining
controller checkpoint handles, zero task holds and an archived net matching
the sum of the individual debits.

These observations establish logical cleanup of the exercised private
resources. They do not certify physical erasure, protection against a hostile
host, complete orphan discovery across unrelated cells or the cause of every
historical uninstrumented timeout. Production qualification remains on HOLD.
