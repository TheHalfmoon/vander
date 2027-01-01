# R036 independent review

Reviewed 7a88cddaf2df5fc4b45b0a465208bcc979e719e1 across control/intervals.py, control/witness.py, control/jobs.py, commercial/reconcile.py and their Linux development guides. The delayed-write drill ran after HEAD advanced to 35b005d, with no changes in control or commercial.

## Finding requiring correction

Medium. A validly signed usage interval entirely before the lease can reconcile as matched. The check in control/intervals.py _check_usage establishes start < end <= recorded < deadline but has no authoritative lower bound. commercial/reconcile.py interval_events checks the live deadline, box and lease yet cannot tell when that lease began. I replayed the two real pwd commands from control.test_metered in an in-memory test variant. I read the verified records, removed their sequence fields and appended them under a fresh test journal and authorized signer with both timestamps shifted back by 60 seconds, preserving duration, UTC day, operation, lease, deadline and measured statistics. Starts were 65.107 and 65.500 seconds before the deadline. Each grant lasted just six seconds. The bridge signed both records and reconcile returned matched. This demonstrates inconsistent signed input, without any worker key access. Store the actual grant start or derive it from a trusted persisted duration and deadline. Enforce it at append and compare to the controller at reconciliation. Add a same-day negative test.

## Independent observations

Ubuntu WSL with Python 3 and cryptography 46.0.5 ran VANDER_RECOVERY_LINUX=1 python3 -B -m unittest -v control.test_intervals control.test_metered commercial.test_reconcile. All 13 passed, including rotation, tampering, sequence gaps, duplicate contention, paired rollback with an external checkpoint, precommit and postcommit exits, and the two real launch reconciliation.

I killed the dedicated supervisor with SIGKILL after observing the live wait workload under Bubblewrap. After the deadline the sweeper quarantined the operation, retained the 140 micro-unit hold and recorded zero samples and zero command journal rows. The interval tip remained at zero. Recovery refused NO_WITNESS. The runner disappeared, and scratch remained as the operator guide warns. I cleaned up the isolated test scratch.

I also blocked the SQLite usage journal with BEGIN IMMEDIATE for 4.6 seconds across a real one-second pwd dispatch. The command exited 0, the supervisor quarantined the launch and returned termination proof, and all three counts remained zero with the hold intact.

## Scope

Keep partial. The one-shot development path estimates memory using the largest child RSS and counts UTF-8 input bytes at dispatch. The bridge correctly checks the snapshot but sends zero storage time. It expects an isolated task log ending at the selected archive, while dispatch can claim from a wider queue. Operate with an isolated queue or route logs by the claimed task. No automated paired rollback prevention at append, durable cross-store settlement recovery, continuous storage, delegated cgroup verification, physical power-loss validation or independent host assurance was established. No VM or PostgreSQL tests were run for this review.

## Remediation retest at 82be5536cbc6c1eeb1af28688a9bd157fb6bd8ef

The pre-lease finding is resolved for the tested Linux development path. All 14 tests in the same WSL suite passed. In an independent variant using two real launches, the original 60-second backdating of each interval now failed with INTERVAL_WINDOW at append. Moving issued and both timestamps back two seconds together created a structurally valid signed test journal. The adapter rejected that journal with LEASE_WINDOW because issued differed from the controller audit record. The original unmodified archive still matched. The broader scope limits above remain.
