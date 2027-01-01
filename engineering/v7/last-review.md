# Independent review of R056 and R066

**Decision — hold both pending correction and retest.** This review covers the R056 changes in 9581bf0 and the R066 working tree at first inspection. No VM or external assessment was run by this reviewer.

## R056 · High · A replacement ledger can suppress deletion history

In distribution/deletion.py, initialize returns the origin seed and _head starts with the raw seed. After erasing target in the historical fixture, I initialized a separate ledger and set its origin via INSERT OR REPLACE to the authentic current head. Restoring with the unchanged trusted head succeeded. The original digest returned in the restored target row. Credentials remain revoked. This requires replacement of the ledger and knowledge of the trusted head. Protecting the external head against modification alone cannot prevent this substitution.

Compute the initial head from a domain-separated commitment to the random origin, consistently at enrollment and verification. Account for existing enrollments if any. Add a regression requiring rejection before destination publication for this substituted ledger. Repeat legitimate empty, populated and stale-ledger restore tests.

## R066 · Medium · Missing host evidence passes rehearsal

In supply/readiness.py audit, the versions mismatch query passes vacuously for an empty table. I ran the complete upgrade and revert fixture with a reinstated demo incident, removed all versions rows and observed an empty rehearsal_holds list. This can misreport recovery success after evidence loss. Production remains HOLD.

Require nonempty and complete host membership matching the expected fleet, including boot, owner and release consistency. Retest removed individual rows, an empty table and a legitimate complete drill.

## Evidence

Native Windows python -B -m unittest distribution.test_deletion supply.test_readiness passed the patch drill and skipped three Linux-only tests. I reran those three with the exact microvm schema string extracted from the source AST plus incidents.SCHEMA in an in-memory module, bypassing the Linux import and skip only. All three passed against real SQLite temporary files. Both independent negative probes above reproduced despite these passes. The existing rc7.log reports guest exercise, 27 samples, net_u 15, restoration, removal, signed return and four terminated boxes for package 123df19d898778ecd3fd26ce4bac9e7c206684d02e36d6e671a1a8f5ae55f708. This is prior rehearsal evidence only. Independent external security assessment remains outstanding.

## Independent functional recheck of the patched working tree

Both reported findings pass retest. Under Ubuntu WSL, `rtk proxy wsl -d Ubuntu --exec python3 -B -m unittest distribution.test_deletion supply.test_readiness` passed all five tests without skips.

R056 now derives the initial head from the same domain-separated origin commitment at enrollment and verification. The substituted empty ledger and stale ledger failed before publication. Populated recovery preserved the unrelated row and applied the deletion. An additional probe confirmed that a genuine empty ledger restored successfully with the new initial head and rejected the raw seed before publication. Legacy checkpoints require separate handling if any exist.

R066 now compares nonempty active worker membership against configured hosts and recorded versions, including boot identity, owner and release. The complete drill cleared rehearsal holds while production stayed on HOLD. Missing one or all versions, wrong owner and wrong boot restored the rollout hold. Independent probes also confirmed the hold for a wrong release and a draining expected worker, with clean results after undoing each change.

This supersedes the initial hold for these two functional findings only. No VM run, legacy migration or external security assessment was performed in this recheck.
