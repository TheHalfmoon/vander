# R023 implementation readiness review

Reviewed all of engineering/v8/source-reuse.md at 9467d7c038d618fa318ced6c5fa84c4e41ffbee7. Disposition remains partial. Keep redistribution on hold.

**Major R023-01, lines 5-12 and 18, replay and recovery.** The command sequence omits a stop condition and ends with a notice check independent of the regenerated inventory. A failed comparison can be followed by a successful final exit. Inventory tests check removed and changed origin files through manage.validate. They do not exercise selection or recovery. Require every command to succeed, run the four suites below with VANDER_ARCHIVE=../publication, VANDER_SOURCE_CACHE=../cache, VANDER_LINK_ASSETS=../dev-assets and VANDER_LINK_CACHE=../cache on the reviewed host, and require zero skips. Specify a separate upgrade check that rejects a generation missing each new record, leaves the current generation active and permits an explicitly authorized compatible return. Retest with a changed regenerated file and verify failure stops the sequence. Open.

**Nit R023-02, line 14, guest evidence.** The audit rebuilds three initrds and compares their digests to SPDX pins. It does not inspect installed initrds. Describe the digests as reviewed pins or verify installed files separately. Retest by comparing all three recorded guest hashes with the corresponding initrd entries in the pinned manifest. Those comparisons passed. Wording remains open.

Local verification ran python -B -m unittest supply.test_notice_audit supply.test_ubuntu_archive supply.test_link_audit distribution.test_release.Inventory. Thirteen passed. The signed snapshot and live builder checks skipped because their fixtures were unavailable. The committed report lists 25 and 5 registry versions, leaves the publisher musl revision unresolved and records HOLD. No live Ubuntu replay or upgrade selection was established by this run.

## Resolution by integration owner

R023-01 corrected. The replay uses set -eu. A changed comparison file returned nonzero and the subsequent marker was never written. All 30 selected Ubuntu supply and release cases passed with both live fixtures enabled. The fresh signed KVM drill rejected ten incomplete upgrade packages and verified unchanged selection after each attempt. It then upgraded, restored and returned with a synthetic compatible predecessor. Five sandboxes terminated, removal succeeded and 32 samples were recorded before restore. R023-02 corrected to refer to reviewed pins.

Keep C. The publisher static member set, exact linked musl, outstanding attribution and per-file rights have not been established. The [replay](source-reuse.md) separates those limits from authenticated archive evidence.

At e8dcd27 a separate reviewer passed the five cache tests, offline verification including the signed Ubuntu publication and a direct Cargo.lock byte comparison. Minor issue in engineering/v8/source_cache.py. A preexisting lock was checked against SPDX without comparing the source member. Now compare the source member with the SPDX digest every time. All five cases and offline verification passed again. No publisher attestation inferred.
