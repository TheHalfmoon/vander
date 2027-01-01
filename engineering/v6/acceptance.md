# Evidence ledger

[Reviewed implementation](https://github.com/TheHalfmoon/vander/commit/3e515666f63af4190d6528424002cdfa91fa6da2) on codex/vander-v6-engineering-closure. No production sign-off. A later evidence commit changes only engineering/v6 records. Obtain its ID and tree with the [remote procedure](resume.md).

|Phase|Verified / partial / blocked of 71|Historical accounting|
|---|---|---|
|V1|20 / 41 / 10|87 executions, 79 distinct|
|V2|20 / 41 / 10|139 executions, 117 distinct|
|V3|35 / 28 / 8|216 executions, 186 distinct|
|V4|35 / 28 / 8|256 executions, 221 distinct|
|V5|35 / 28 / 8|260 executions, 223 distinct|
|V6|35 / 28 / 8|Separate runs below. No new acceptance credit.|

Six of the eight blocked items are external. The two others remain in the 30 engineering items. Ten V2 extensions are excluded. 0/30 closed. W00 alone accepted, zero awaiting external qualification alone. No partial feature was converted to an approved deferral.

## Exact clean implementation

The [clean selection](clean.ps1) ran in a fresh GitHub checkout. 31 Python tests on Windows, six Node tests and 11 Linux worker and PTY tests passed, zero failures or skips in those selections. Baseline and corruption, both generated provider captures, signed live installation and PG18 crash/reversal passed separately. No counts from those scripts are added to 48. The archive matched [the inventory](inventory.json). There were 16 samples, 14 net shadow units, three terminated sandboxes, signed return, successful restore and removal. Crash injection before and after commit yielded two boxes, two create events, two readers, two worker logins, preserved history and four retired responses. The PTY test used the real retention clock. [20 timed tasks](economics.md) are separate.

## Wider regression across implementation commits

The baseline V5 regression and KVM checks preceded implementation. The subsequent rolling [regression selection](regression.ps1) ran across development commits. 284 top-level Python test executions and eight Node cases passed, with zero reported failures or skips. Repeated database modes count separately. No nested mutation tests, Go tests, manual checks or browser scenarios are counted in 284. The clean selection overlaps it. Do not add the runs or present the rolling run as a single immutable checkout.

The uncached TestOperation, TestCap, TestJourney, TestSleep, TestForkGC and TestCapCaller passed in their applicable packages. Deliberate mutations were rejected. The PG18 race reported 64 requests, 16 clients, 10 admissions, 54 denials, 20 settlements, 100 charged and 30 absorbed. The previous reader delivered three events in four attempts. The expanded cutover delivered 18, with zero stale spawns. The real guest Python, TypeScript, CLI and MCP journeys, bilingual UI, Xvfb, preview revocation and source pins passed. Earlier reviews include conditional skips in their own scopes. See [review](review.md).

The original V5 archive command omitted api.json. Use [the corrected recipe](pg.md). A concurrent temporary PG18 attempt collided on port 5432. Sequential fresh-cluster reruns passed. The [jailer probe](jailer.md) refused the proposed launch. The [timing run](economics.md) missed both tail targets. Production IO, independent fencing, tenant write isolation, hostile code, provider infrastructure, removed-record recovery and production load were not qualified. A pass on an expected refusal does not qualify the prohibited path.
