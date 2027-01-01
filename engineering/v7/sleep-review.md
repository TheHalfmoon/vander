# R037 and R038 independent functional review

Reviewed bcc849eb9fdbccbf0dc6b03602adf4b34c5a4fb4. Keep both partial.

- R037. A committed, unconsumed pause survives restart while the owner and box remain valid. Wake requires an empty old scope and matching guardian receipt. Once consuming is committed, recovery falls back to fenced termination and waiver. The vault key and file are destroyed before replacement boot, so a controller interruption or failed boot here loses the checkpoint. A READY controller loss also terminates after fencing. The KVM test covers orderly restart with a completed pause.
- R037. A deterministic in-memory probe set clock to 100.99 with an already idle box and requested one second of protection. protect returned 101 and idle_due was true at 101, only 10 ms later. control/sleep.py lines 52–66 truncate the start time. Use precise deadlines or round positive deadlines up, retaining immediate release for zero.
- R038. The codec binds the profile and metadata and validates both members before sealed descriptor handoff. Cell launch rechecks hashes, nonce and tick. Vault tombstones survive a controller-only rollback. This assumes a trusted live local vault. Restoring the vault itself remains outside the guarantee.
- R038. control/sleep.py lines 200–214 delete the snapshot then carry a nonzero size through replacement boot. control/microvm.py record charges the previous size and PID state for that interval. An in-memory probe with 268435457 bytes and 500000 us of replacement boot added 128500000 MiB-us of storage and zero RAM after deletion. End retention at disposal and test exact meter deltas. The KVM test checks positive storage and agreement with the same ledger.
- The disk refusal test mocks fits. It does not reproduce a write-time full disk. The three concurrent requests replay one idempotency key. Distinct competing wake requests and interrupted consumption need separate coverage.

WSL Ubuntu, VANDER_CELL_ASSETS unset, python3 -B -m unittest -v control.test_vault lab.test_portable.Portable lab.test_guardian. 14 passed, one KVM case skipped. Two additional in-memory probes above. No VM or PostgreSQL executions in this review.

## Retest at 3cd908c5edbf55e7c8150aa1df758a1e1c9fd126

The original lease and accounting probes now pass. At 100.99, one second protects through 101 with expiry at 102 and zero releases immediately. For 257 MiB rounded storage held for two seconds including 500 ms boot, the measured increments were 514000000 MiB-us storage and 128000000 MiB-us RAM. The key now survives until boot acknowledgement and the READY transaction commits. A fenced precommit interruption resets consuming and allows a retry while authorization and TTL remain valid. A crash after READY still follows the active-session termination path.

Ran WSL Ubuntu with VANDER_CELL_ASSETS=../dev-assets and python3 -B -m unittest -v control.test_sleep. First run failed at c.stop(box), line 103, with WAKE_FAILED after 17.622 s. A rerun with a transient traceback wrapper on drive passed in 19.742 s and a plain rerun passed in 23.405 s. Repository HEAD advanced with unchanged control, lab and clients paths. The first failure remains unexplained. The broad _restore exception handler also labels post-wake drive errors WAKE_FAILED. Preserve the original error and distinguish post-wake failures.

Passing runs cover injected ENOSPC at portable.save, a restore exception after claim, four competing distinct keys with one winner, guest state continuity, exact restart billing and denial after controller-only rollback. No process kill during boot, real filesystem exhaustion or managed vault rollback was exercised. Retain partial status.
