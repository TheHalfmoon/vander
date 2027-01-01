# Independent functional review of R050–R052

Decision — Accept the controlled local exercises. Keep all three requirements partial. Tests ran as an ordinary WSL Ubuntu user with synthetic private fixtures. This review does not grant production or security approval.

## R050 · Medium · Corrected and retested

The initial replacement Session reset record_disabled after a denied recording attempt. It would have allowed a new recording grant during the same supervisor session. interactive/guest.py now carries the lockout across replacement. The revised interactive.guest_check passed independently with a 60-second delegated user scope. Both before and after guest loss the owner received 403 for persistence after the denial. The stale controller lost input and the new viewer recovered the edited frame. The audit sample showed 4 frames, 9,769 PNG bytes, one recovery, 1,340,032 CPU microseconds and 135,933,952 peak bytes. The check also exercised the 32-edit cap and verified both workers exited. Eight interactive.test_session cases passed. Recovery and takeover audit still depend on supervisor memory. Test supervisor loss and durable audit before wider use.

## R051 · Medium · Corrected and retested

The original admission count included every parked box, preventing a paused sibling from resuming even with a worker free. control/microvm.py now counts runnable boxes and pending work under the write lock. The initial sibling test also expected a live parent's working directory to disappear prematurely. lab/cell.py discards state and memory on restore and removes the directory on exit. The revised assertions distinguish these lifetimes.

The first three-case log also contained a stop timeout in test_fork. The subsequent log passed siblings, fork and orphan branch in 25.888 seconds. I separately reran Journey.test_siblings with the development assets and observed a pass in 24.515 seconds. It covered a child pause and resume, concurrent sums 20 and 21, parent sum 7, separate caps 900 and 1100, zero final holds and directory removal. Passing reruns do not establish the timeout's root cause. The rejected underfunded request precedes restore. Interrupt the second restore in flight and check the survivor, references and settlement before claiming partial-failure coverage. File unlink alone does not demonstrate secure erasure.

## R052 · Medium · Open and documented

All ten tests in builds.test_volume, builds.test_policy and builds.test_catalog passed independently with VANDER_VOLUME_TEST and VANDER_CATALOG_TEST enabled. These cover the isolated builder, limits, tenant and writer refusal, provenance, integrity checks, upgrade, rollback and normal deletion for the numeric fixture.

FixtureVolumes.change commits state before its finally block releases the writer. I simulated an interruption by raising RuntimeError at detach after a real successful guest run. Reopening the temporary database showed total 21 and a held writer. Both run and delete returned volume unavailable. This matches the operator cleanup caveat in volumes.md. Add fenced recovery for abandoned leases and an operation receipt to distinguish committed writes from failed attempts. Retest interruption before and after commit with reopen, explicit fencing, exactly one increment and successful cleanup.
