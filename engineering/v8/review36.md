# R036 implementation readiness review

Reviewed 07a9c51f201977d68bec87757c3d70d88df5df57 against the EGM implementation-readiness standard. **Partial. Keep R036 open.** Windows `rtk proxy python -B -m unittest control.test_resource_intervals` passed all ten tests. Linux drills were not rerun. Both additional probes used disposable databases.

## Major -- Archived boot identity is unbound

`engineering/v8/meter.md` lines 9 and 17, statement reconciliation. The signed archive includes samples without boot or epoch (control/evidence.py lines 29---34). Reconciliation rejects restart actions but compares the binding only to live vm_sessions (control/resource_intervals.py lines 187---198). I used a synthetic signed boot/stop statement with the real evidence.history verifier. After changing the live session from nonce/boot to B/newboot and creating fresh valid chains and a receipt for B, the identical archived revision still returned posted 2, shadow 3 and zero CPU delta. A replaced session can appear to match historical evidence. Include per-box epoch and boot in the authenticated archive, check both against the receipt and live session, and reject legacy missing bindings for this comparison. Retest the unchanged archive with both sessions, expecting only the original to pass. Keep the restart test.

## Major -- Window enforcement occurs after both commits

`engineering/v8/meter.md` lines 15---17, append and recovery. Starting with Resources.setUp(), append sample(1) through sample(61), closing on 61. The writer reported closed and 62 records. Reopening and posting both raised WINDOW. The 60-second check exists only in history (control/resource_intervals.py lines 96, 132---146). A successful close can leave both stores unusable for recovery, though settlement rejects the overrun. Restore the initial timestamp on reopen, check elapsed time before either insert and document fencing on expiry. Retest closure at 60 seconds and rejection at 60 seconds plus one nanosecond with unchanged tips, including after reopen.

The acknowledged sampling, independent durability and service-wide recovery limitations at line 29 remain outside this drill. Neither probe created a customer debit.

## Retest

The archive now authenticates each VM epoch and boot. Reconciliation checks the signed record and the current session against the meter. The original archived statement fails with a substituted binding and freshly signed replacement chains. The writer now enforces 60 seconds before either commit, also after reopening a partially completed chain. Twelve resource tests and 25 combined resource, interval and commercial cases passed including the one-nanosecond overflow. The direct and HTTP drills passed. CPU delta was zero. HTTP posted 5 versus 6 shadow micro-USD. Retain C for multi-epoch accounting, separate host custody, service-wide integration and measurement accuracy.
