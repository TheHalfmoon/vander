# R037 · Independent review and correction

A fresh reviewer inspected 45d35747a199c17c5461b38ec1d194f7cac608b0 and ran both Teardown cases on Ubuntu. The following is the integration owner's record of that review.

**Major R037-01.** The original cancellation test at control/test_wake_recovery.py lines 200–211 could pass if cancellation became final before the replacement process was fenced. The reviewer requested that fencing be held back, with a pending ticket, refusal of a racing command and a retained hold. The revised real VM test now blocks Channel.close after releasing the boot response. The ticket remained pending, a second submission returned 409 BUSY and 600 units remained reserved. Releasing the barrier allowed cancellation, an authorized retry, result verification and single settlement. Resolved within this profile.

**Minor R037-02.** The controller kill test observes a live replacement and an uncommitted wake, without observing the internal acknowledgement. The [record](wake.md) now states that exact boundary. Retain C until unexplained historical stop failures are characterized with broader timing and pressure evidence.

Panel 10 reproduced owner expiry between boot and acknowledgement in control/sleep.py using distinct credentials. Major. The ticket succeeded and the snapshot was consumed. No continued guest execution was established. Both authorization checks now run at each boundary. Expiry and revocation failed on the old code. The corrected mocked boot tests pass and include a valid distinct actor.
