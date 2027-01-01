# R049 independent functional review

Decision — pass for the local encrypted frame store and synthetic loopback integration. Real guest recording and independent privacy qualification remain open. This review covers the working tree over 3795577, with SHA-256 prefixes 9FD8C5C08293 for recording.py, 5B6A39DFDBDA for session.py and 98C3FA77ECEC for corrected viewer.js.

## Scope and evidence

Reviewed interactive/recording.py, session.py, live.py, desktop.py, viewer.html, viewer.js, test_recording.py and engineering/v7/recording.md. Checked owner authorization, viewer opt-in, pause, bounded encrypted frame persistence, playback, revocation, retention, restart recovery, deletion and audit history.

- python -B -m unittest interactive.test_recording interactive.test_session passed all 15 tests. Both loopback HTTP handlers used synthetic PNG callbacks. Abrupt child exit preserved committed data and denied the previous viewer after restart. Other tests covered revocation during capture, expiry during playback, frame eviction and rejection of substituted ciphertext.
- node --test interactive/session.test.ts passed both tests. node --check interactive/viewer.js passed.
- In extra disposable browser and guest fixtures I started recording, appended a synthetic frame, replaced the invitation and confirmed the archive was empty and old playback denied. I then recorded again with an eight-second deadline, closed, advanced nine seconds and reopened with default retention. Owner recovery was denied. Both histories showed consent, recording, revoke, consent, recording, expired.

## Low — audit display encoding, corrected

The original interactive/viewer.js audit handler joined fields with U+00C2 followed by U+00B7, adding a stray character between each item. The stored events were unaffected. Remove U+00C2. After correction a Node stub of the DOM and fetch invoked the actual audit click handler twice in separate runs. Each displayed “No viewer · Not recording · 0 stored · 0 dropped” with no U+00C2. Syntax check passed. Closed.

## Limits

The viewer presents the latest recorded still. The Python interface returns up to 16 requested frames. Tests used no physical display, real browser, guest VM or external network. The embedding service remains responsible for trusted identities, a reliable clock, a single session per database and separate key custody. No claim of production readiness or erasure from backups.
