# R042 independent functional recheck

Compared 7bff042 with 58ba5e11d1f9b7d6b32bc5f73aeb68896df93144. Reviewed the incident workflow, VM snapshot validator and their tests against panel 06. This review covers the ordinary single-writer Firecracker development cell.

**Major finding from panel 06 corrected within that scope.** The owner credential alone can no longer clear a suspension. The trusted process pins a reviewer key once. The owner presents a signed, case-specific five-minute decision. Reinstatement rechecks aggregate balances and commits the decision, reviewer audit and owner transition together. A replay now fails with INCIDENT_STATE. Existing operator integrations must use the signed flow. No other in-tree Python caller needed migration. The aggregate scan checks both table sizes in the same transaction and refuses oversized cells.

**Major residual risk for continued operation.** Above 8,192 movements or budgets, even an unrelated case can remain blocked indefinitely after a mistaken suspension. The movement history is immutable. The cap bounds aggregate work only, and confirmation still checks each affected session while holding the writer. Before larger deployments, implement reconciliation against verified checkpoints with a complete audit trail. Repeat drift, parallel appeal and live multi-session tests across the checkpoint and measure writer stalls. Keep history intact.

**Major residual risk for independent operation.** The local host controls key setup, clock, database and guardian trust. Separate reviewer custody and external stop verification remain unqualified. Qualify these on an authorized deployment and repeat restart, missing receipt, overlapping cases and clock tests. The durable sleeper subclass is excluded by the exact MicroVM type check. Its incident behavior under load remains untested.

**Retest.** Verified Linux HEAD at the full revision above. As ordinary Ubuntu WSL user with KVM and VANDER_CELL_ASSETS pointing to the prepared dev-assets directory, ran python3 -B -m unittest -v control.test_incidents distribution.test_deletion. Nine passed in 6.663 seconds with zero skips. Coverage included twelve concurrent redemption attempts with one success, expiry, restart invalidation, ledger limits and drift, live reclamation, damaged proof, quarantine recovery, overlapping suspensions, relaunch and historical deletion recovery.

**Compatibility.** The deletion fixture removes both appeals and guardians. I separately used its temporary database with the current VM schema and validate_db(vm=True). Current, guardian-present pre-appeal, and current with empty terminal inputs all passed. An extra column on the appeals table produced Schema mismatch. Preserve the guardian-present case in a regression test. This is a minor coverage gap.

**Decision.** Accept the correction for bounded local engineering. Hold production acceptance and any claim of independent host authority or durable sleeper coverage.
