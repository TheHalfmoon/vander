# Independent recheck of 7aeee8d975bfa44f435391faba7b24bd6fe267cf against 58ba5e1

## Resolved for newly sealed sessions

The new SQL in control/microvm.py:344 clears terminal frames on both settlement and recovery. I reran the earlier in-memory SQLite reproduction against the actual schema, extracting seal via AST on Windows. Service.read returned the first frame before seal and HTTP status 410 via Problem afterward. The operation remained succeeded. control/test_microvm.py:262-265 now requires that result from the real service. I launched no guest. engineering/v7/terminal.py and replay.sh now include a Firecracker four-client success journey. return9.log alone does not attest the separate four-client and negative parity tests.

## Major R045. Previously terminated sessions can retain output through upgrade

I applied the predecessor seal from git show 58ba5e1:control/microvm.py to the same fixture followed by the new reconcile at time 60, deadline 45 and default retention 3600. Service.read returned frame 1 from the TERMINATED box to the same actor. Startup at control/microvm.py:174-176 only recovers nonterminated boxes and reconcile at lines 300-303 waits for deadline plus retention. This is a service-level reproduction for an otherwise valid submitting credential. The acceptance drill revokes its credential. It does not demonstrate this access on its own restored database.

Scrub terminal frames on already terminated boxes transactionally before serving an upgraded or restored database. Replay a populated predecessor database with an unexpired actor and assert immediate 410, intact status and history, and unchanged unrelated rows. Account for old retention behavior when authorizing a return to a prior version.

## Scoped pass for real predecessor and return admission. Hold independent RC1

return9.log records external_predecessor true. Its previous SHA-256 3f16ed141e1f39fe36ecefd0dd6b291a770222b000a9562b20293efb8253c35a matches the package in release8.log line 292. The new package is fb771526a5e1ca2a8020f2f4f3419c69e856bda99e2c15d26319d0c700250ca5. distribution/accept_vm.py checks distinct digests, signs a forward sequence for the earlier code, compares history and credential redaction, executes after return and checks five terminated sandboxes. The supplied log confirms restore, return admission and removal. Its 31 samples and 11 net units describe the before snapshot.

The PTY branch at lines 137-169 runs only on the initial predecessor. Run it also on the restored candidate and assert real 410 after stop before revoking its credential. Bootstrap still comes from the checkout and signatures are local. Repeat the complete journey using an independent bootstrap and authenticated releases before granting RC1. Retain partial R045 pending migration cleanup and cross-client negative parity.

## Follow-up at 53441ce083c0096692455a17abe6c3d7e267a13d

Resolved on candidate initialization. This supersedes the earlier migration and candidate PTY findings. I repeated the SQLite fixture with 58ba5e1 seal and the current reconcile. The terminated transcript still returned frame 1 before cleanup. Applying the exact startup SQL extracted from control/microvm.py:175-176 changed one row, and a second application changed zero. The original actor then received Problem status 410 while poll remained succeeded. A different ready sandbox terminal and a nonterminal command on the terminated box retained their frames. This exercised the SQL and service read path in isolation on Windows. I did not construct a VM or run a workload.

distribution/accept_vm.py:156-179 now exercises live PTY output, reconnect, input, resize, exit and summary continuity on the predecessor, restored candidate and returned predecessor. The candidate performs a real post-stop 410 check before credential revocation. Lines 237-240 require two terminal operations and zero retained frame columns before return. Supplied old9.log records candidate SHA-256 5d79a8876d5e43f654abbf36ef1435b990ea5ed9102c68930e25210da7d1736e with the same external predecessor as above. The run reports restored, return admission, five terminated sandboxes and removal.

The old version can still retain newly generated transcripts after return. The drill checks 410 only on the restored candidate and checks the stored frames before rollback. Describe this limit when authorizing a return or select a patched predecessor and repeat both checks after return. Original backups remain separate from the live database cleanup. Cross-client negative parity and fresh independent release acceptance remain outside this evidence.
