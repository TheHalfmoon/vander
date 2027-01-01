# R037 and R051 · Replacement boot and stop recovery

Run from a private Linux checkout with the trusted V7 kernel, guest and Firecracker assets. Use an ordinary user with systemd user delegation and KVM. No root, public traffic, arbitrary programs or customer data are involved.

    export VANDER_CELL_ASSETS=$(realpath ../dev-assets)
    python3 -B -m unittest -v control.test_wake_recovery control.test_sleep \
      control.test_microvm.Journey.test_fork control.test_microvm.Journey.test_siblings \
      control.test_microvm.Journey.test_restore_loss

## Shutdown evidence

On 9467d7c the original restart test passed once in 12.771 s. Three real encrypted pause and resume cycles followed by a single injected ENODEV during the controller's stop-time cgroup.events read reproduced a failed stop with RESUMED_OSError. The VMM had already stopped. The guardian requires an empty or removed scope and writes its receipt before normal exit. A second read by the controller can race systemd retiring the empty cgroup. The prior controller caught only ENOENT. This explains the injected failure. The uninstrumented V7 errors did not preserve enough evidence to attribute all historical timeouts to this race.

[Controller fencing](../../control/microvm.py) now retries the cgroup observation at most three times without extending any deadline. A missing directory or an empty readback is still required for a same-boot scope, together with the authenticated guardian receipt. Occupied scopes and persistent unreadable files do not release a hold. Unexpected permission errors propagate. Tests cover ENODEV, ENXIO and ENOENT with empty and occupied readbacks, persistent ambiguity and permission denial.

## Replacement and cancellation

[Recovery tests](../../control/test_wake_recovery.py) kill a disposable controller with SIGKILL after observing a real replacement Firecracker process while the frozen claim is consuming. They require the replacement guardian receipt, empty scope, interrupted ticket, original paused state and retained 600-unit hold. A new controller restores exactly once, verifies the saved result and guest sequence, settles once and releases all holds. The kill point precedes the durable wake commit. It does not assert a specific internal Firecracker load instruction.

A cancellation injected while the live boot acknowledgement was held originally returned WAKE_FAILED and exposed an empty queue slot before the replacement was fenced. [DurableVM](../../control/sleep.py) now preserves the stop reason and defers completion for a consuming snapshot until fencing. The cancelled command leaves the checkpoint reusable. The next authorized read returned the saved result.

## Sibling interruption

The new sibling case closes the actual controller-to-guardian input during replacement after observing Firecracker and before any boot reply is readable. The failed sibling has authenticated stop proof and no hold. The parent and survivor retain 1200 units. A replacement fork and survivor return the original result. Final holds and in-memory checkpoint references are empty. This complements the existing lost-acknowledgement and independent-write cases. It does not establish physical storage erasure.

On the WSL2 development host the nine cases before adding the sibling interruption passed in 64.080 s. The sibling interruption passed separately in 6.094 s. These are local engineering observations. Recovery after loss of the independent vault, secure physical disposal, distribution qualification and production reliability remain outside this evidence.

The READY transaction checks the original owner, requesting actor, job, incident and box lifetime at a single timestamp after boot. See control/test_wake_recovery.py for the acknowledgement barrier and settlement assertions.
