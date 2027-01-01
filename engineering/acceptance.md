# Vander · Founder decision and EGM record

1 January 2027 · [reviewed implementation](https://github.com/TheHalfmoon/vander/commit/2fb8e53a700082753b1a6317bdf07f061a75fdd8) · [PR 2](https://github.com/TheHalfmoon/vander/pull/2) · [coverage](coverage.md) · [reproduction](README.md)

**Conditional GO for synthetic local engineering only.** All nine product gates remain HOLD. The local UI and clients drive real transactions. A sandbox row represents simulated state. No customer workload, customer data, spending, paid deployment or live charge was authorized for this run.

النسخة المحلية تعمل لاختبار الواجهة والميزانيات ببيانات اصطناعية. تشغيل شيفرة العملاء والإطلاق التجاري معلّقان. أفضل هامش استضافة محسوب 23.79٪. الأولوية التالية لإثبات العزل وإيقاف التنفيذ بصورة مستقلة والتحقق من التكلفة الفعلية للمهمة الناجحة.

Of 71 original groups, 20 are verified within their stated scope, 41 partial and 10 blocked or deferred. W00 alone meets its order gate. W01–W19 retain predecessor, evidence or qualification gaps, including W16 with a negative model decision and no signed price approval. Additional checks cover installed documentation, the fixed namespace process, webhook retries, custom-price recovery and concurrent latency. Keep the [planning dashboard](../docs/vander/dashboard.html) for original decisions and use the bilingual console at the local root for working state.

## Independent engineering review

Applied EGM critique and implementation-readiness methods using three independent fresh-context Codex reviewers across five panels. No Google participation or endorsement. Early integration review retained Python for the lab, rejected unverified custom VMM binaries, addressed replay collisions, restricted event access, reconciled expiry within the request transaction and added ancestor reconciliation to recovery. No planning sign-off transfers to release.

First independent pass at [fdbc038](https://github.com/TheHalfmoon/vander/commit/fdbc038293f81c185963eb51c5378b316ef13484). Five distinct actionable local findings after merging duplicates. Four closed, one partially addressed. Live qualification gaps are grouped below. Reviewers retested the [corrected implementation](https://github.com/TheHalfmoon/vander/commit/2fb8e53a700082753b1a6317bdf07f061a75fdd8). Subsequent evidence files are outside the bundle.

|Panels|Finding and remediation|Disposition|
|---|---|---|
|A/D|Changing task limits changed a receipt at the same version. Reject task and sandbox limit edits with 409. Replayed refund advances once.|Closed. D passed 18 selected tests.|
|A|Global transactions and repeated scans. Select due rows with indexes, batch receipts, aggregate the current day and publish contention measurements. FIFO failed the throughput guard.|Partial. Serialized writes and unbounded journal history remain.|
|B|Custom pricing prevented emergency drain. Operator accepts matching price configuration. Test restart, drain, revoke and backup.|Closed. A/B passed five distribution tests and receipt regression.|
|B/E|First installed W00 failed due to absent operator guide. Require guide and samples, gate the installed verifier.|Closed. Independent clean package and W00 passed.|
|C/E|RTL test switched to English before operations. Add VANDER_TEST_AR=1 to retain Arabic for operations.|Closed. Installed Python, TypeScript and Arabic Edge journeys passed.|

One operational safety defect in this list was the blocked drain. No independent penetration test, identity-provider review or proof of tenant isolation. Keep stock Firecracker disconnected. No inference about unknown security defects from green tests.

## Acceptance evidence

Clean single-branch GitHub checkout, Python 3.14.7, Node 24.19.0, SQLite 3.50.4, local Edge and Playwright. Commands in the [operator guide](README.md). Independent reviewer built and installed 102 files, SHA-256 `ae5a21da5a092b72c57ae53a90a4d34ade30d5e3089ce41eac3cd02db9c27057`. All archived bytes matched the reviewed tree. Rebuild from the pinned commit using [distribution instructions](../distribution/README.md). This digest is a reproducibility reference only.

|Counted suite|Passed|Failed|Skipped|
|---|---:|---:|---:|
|W00 named tests|8|0|0|
|Python component and release modules|62|0|0|
|Python client discovery|6|0|0|
|Node SDK|3|0|0|
|Control service repeated on PostgreSQL 18.7|8|0|0|
|Total test executions|87|0|0|

79 distinct named cases. Excludes duplicate reviewer runs, nested verifier reruns, probes and standalone journeys. An early distribution module import error was corrected. Additional passes include both client fixture replays, the latency evaluator, 17 corruption/control scenarios through both clients, deliberate README manifest drift rejection, both HTTP SDKs, English and Arabic UI, offline browser input, capture, playback and revocation. WSL2 unprivileged Linux with Python 3.14.4 and bubblewrap 0.11.1 passed namespace checks, timeout and SDK exercise. PostgreSQL used an isolated transient cluster and psycopg 3.3.3. The separate baseline race used a temporary directory wrapper, 64 requests and 16 clients, 10 admitted, 54 denied, 20 settlements, 100 charged and 30 absorbed in fixture units. No observed cap violation in these fixtures.

The [100 fixed process launches](linux.json) reported p50/95/99 of 41.407/111.879/130.369 ms, zero failures, 358 ms child CPU, peak 26,932 KiB and zero reported block I/O. See measurement limitations and the [2,000-request comparison](README.md). Preflight returned HOLD with KVM errno 13, missing writable controller delegation, inadequate free memory, virtual host and failed SMT-off check. Live tests were never entered. Their absence is distinct from test-runner skips.

## Nine blocking decisions and next actions

|Gate|Decision|Required evidence before advancing|
|---|---|---|
|Engineering|HOLD|Complete W01 rights, signed build provenance, W03 migration and durable dispatch. Compare the [pinned registry](../supply/launch-review.md) against the [source map](../docs/vander/sources.md).|
|Functionality|HOLD|Connect independent checkpoint, build, commercial and interactive components. Implement real processes, PTY, live streaming, cancellation, packages, desktop and background wake. Validate upstream clients.|
|Security|HOLD|Independent isolation and denial tests, network and secrets enforcement, abuse response, SSO/MFA, storage erasure and audited operator roles.|
|Runtime|HOLD|Obtain authorized physical Linux capacity. Run runtime.host unprivileged. Require approved guest, API 12, jailer, per-VM controllers, grant fencing, watchdog and positive stop before dispatch.|
|Performance|HOLD|Run [controlled cohorts](../docs/vander/bench.md) for warm/cold/resume, density, error, throughput, endurance, network, failover and recovery. No supported concurrency or availability claim.|
|Economics|HOLD|Best physical scenario 23.79%. Validate paid demand and [cost per success](../economics/README.md). Test managed BYOC at $299 with two support hours only after approval. Six hours yields −36.10%.|
|Self-hosted|HOLD|Local simulator only. Require signed offline updates, private networking, audited exports, tombstones and rehearsed hosted recovery.|
|Customer pilot|HOLD|Require W17 evidence, real meter and wallet reconciliation, processor sandbox, verified consent, incident rehearsal and approval.|
|Commercial launch|HOLD|Require measured ≥30% contribution, legal and regional clearance, sustained availability evidence and separate go-live authority.|

Resume from the implementation branch. Run W00 and the operator suite first. Keep the source and host gates closed while implementing least-privilege PostgreSQL roles, durable work claims, bounded retention and restart reconciliation under W03. Follow the [order acceptance matrix](../docs/vander/orders.md). Preserve lab-only defaults until the independent release gates pass.
