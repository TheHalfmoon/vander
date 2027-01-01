# Independent engineering review

EGM-style design, implementation readiness and zoom-out reviews by separate Codex contexts. No Google participation, certification or independent human security approval. Ten topics grouped into four reviewer assignments. Initial V2 triage identified broad serialization, fixed queue, unverified pins, package trust and unearned acceptance risk. At d688cad the measured pool result overturned the expectation of a general speedup. Design reviews followed at 9b7514d (CDE), cc184d0 (FG) and d9ae2ae (ABHJ). Reviewers inspected corrections against [36e5d16](https://github.com/TheHalfmoon/vander/commit/36e5d16cb960e8e892c6ac3d9cd3a42e27cf9c8c), including the independent fresh checkout I. Parent ran the [test selections](acceptance.md). W09 guard and further offline verification were supplemental. Findings are scoped to these changes.

|Panel and severity|Requirement and evidence|Correction and retest|Disposition|
|---|---|---|---|
|A major|R026/R031, language-decision.md vs architecture ADR 5 lacked incumbent scope|Separate Python developer service from proposed Go baseline. Rechecked 100k × 1/16/64 × five gate|Closed clarification. No qualified rewrite|
|B gate|R011–023, research/replay.py and supply/launch-review.md|Offline replay matched recorded 157 files and 29 commits. Reviewer did not repeat live reads. Review imported notices and obtain full deployed BOM before distribution|Static research accepted. R023 open|
|C major|R030/R037/R065, runtime/firecracker.py and trial.py double restore handshake|One lease-aware readiness loop. Delayed guest, timeout and grant-loss tests pass|Closed offline|
|D major|R030/R054 trial.py on error skipped retirement|Move durable cleanup inside error path. Reopen after readiness, checkpoint, cleanup and fence faults|Closed offline|
|D minor|R039/R041 edge/policy.py issuance lost intent|Allowlisted package, preview and invalid categories. Audit tests passed|Closed|
|E major|R032/R033 control/store.py refunded postings without wallet allocation|Immutable links to original debits. Split, excess and duplicate refund tests, wallet vs gross period and archived revisions passed on SQLite and PostgreSQL|Closed locally|
|F major|R054–056 distribution/manage.py compared old backup with new schema|Explicit pinned copy migration. Rejected invalid cutover and cross-schema rollback. Signed schema fixture and separate V2 Service replay passed|Closed for supported SQLite cohort|
|G major|R049/050 interactive/session.py idle viewer retained frames after disconnect|Independent 100 ms sweep. No-request expiry and capture revocation pass|Closed for local viewer|
|G major|R044/045 clients/journey.py and journey.ts missed receipt and revision drift|Versioned simulator fixture. Charge and revision mutations failed. Both clean SDK runs passed|Closed locally|
|H major|R057 economics/prices.py rate string lacked context|Manual-only probe. Wrong URL, tier, unit, currency or region rejected by structured comparison. Six tests passed|Closed at published-rate scope|
|I major|R055/056 distribution/test_cell.py does not cover independent disconnected recovery|Verified signed installer, expired, wrong and lost public key refusal. BYOC tombstone tests separate. Require real trust recovery and deletion replay after rollback|Open W15|
|J major|W04 onward unavailable historical commands presented as runnable|Separate original command and current probe, retain acceptance text. Checked module presence, clean suites and exact Go matches|Closed reporting|
|J minor|W09 go test could pass with no match|Supplemental journey.sh requires exact RUN and PASS. Reviewer reread wrapper and parent observed 6 cases|Closed reporting|

These corrections preserve the original order prerequisites. Independent review of local controls cannot establish runtime isolation, provider reconciliation or hardware sign-off.
