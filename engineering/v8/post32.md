# R032 scoped retest at e0d9155321477ac8c4a1325f7400321a0d8800d1

All 16 PostgreSQL 18 tests passed in a fresh isolated WSL archive.

- R032-01 original failure resolved. Injecting a renewal exception after real pwd left SETTLEMENT_PENDING, a 140-unit hold and no journal entry. A second submission returned BUSY and the peer could not claim. Recovery posted one entry and replay returned False. This short command rounded to zero debit, so a replacement hold was affordable.
- R032-02 resolved for the stated tests. Both period balances are checked after revocation. A controlled UTC month transition settles once against the original periods.
- Major R032-03 remains open. In engineering/v8/pg-grants.md line 38 the unconfirmed measurement guarantee omits a revocation race. A peer revoked the key after real pwd returned exit 0 immediately before recording. The job switched to stopping, missed the launched-only measurement guard, then failed STOPPED. Sweep released all 140 units with no journal row. Preserve completed measurements across revocation without renewing authority, or quarantine stopping jobs with unresolved measurements. Retest revocation between runner return and recording with a nonzero charge and duplicate recovery.

Disposition is partial pending the revocation boundary.

## Integration retest

R032-03 addressed. Both launched and stopping jobs can record completed counters within their original physical lease and grant. Stopping jobs never renew. Unconfirmed measurements stay fenced. The real pwd reproduction now retains exactly one journal entry after peer revocation and a repeated posting is a no-op. A nonzero synthetic usage case checks the same boundary and release of the hold. Seventeen PG18 cases passed. The profile remains restricted to controlled test balances.
