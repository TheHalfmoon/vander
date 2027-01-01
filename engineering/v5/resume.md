# V5 · operation retirement and outbox rollback

**Private synthetic development only.** Release implementation [b0c7148fce5970c3303c636c30c27c85e7d1575a](https://github.com/TheHalfmoon/vander/commit/b0c7148fce5970c3303c636c30c27c85e7d1575a) follows the [V4 product integration](../v4/resume.md). The unchanged identifiers and criteria in [requirements](../v4/requirements.csv) and [orders](../v4/work-orders.csv) remain authoritative. This document supersedes the V4 proposed first action for W03. All eleven [HOLD decisions](../v4/blockers.md) stand. One order accepted. No privileges, paid infrastructure or customer traffic.

## R027 delta

In linux-dev with the controller's VANDER_OWNER, VANDER_BACKEND, VANDER_DB and matching tariff, run `python3 -B -m control.operator retire` under trusted operator credentials. This explicit maintenance command uses the default 3,600-second retention, independently of runtime flag changes. Run during a maintenance window. One invocation retires at most 128 responses under the exclusive transaction gate. Repeat until retired is zero. Query work can exceed the write batch size. Use only the supported control service database. The VM launcher has its own lock and lifecycle.

After sandbox expiry plus retention, and only for terminated, released boxes with no unresolved or recent jobs, replace credential-bound accepted response bodies with 410 tombstones. Retain actor, request key and fingerprint for conflict detection. Replay receives GONE. Altered request receives CONFLICT. Output frames are cleared. Signed recovery ACKs remain idempotent. Audit, operation identities, box, credential references and settlement evidence remain intact. This is irreversible redaction. Keep a protected drained backup according to retention policy and never restore a stale copy over accepted writes. Physical erasure, full metadata minimization, distributed witness deployment and key archival remain open.

## Clean replay

Use a full clone with the V3 ancestor and [V4 test prerequisites](../v4/acceptance.md). Prepare a fresh empty sibling named base from the pinned Git archive. The rollback script verifies control file identities against Git. The test uses an isolated local PostgreSQL 18 instance, no cloud services. Avoid inheriting application DSNs or service variables.

```sh
mkdir ../base
git archive a4f0fc1d814799393380e64e95485371cbef0f3f control | tar -x -C ../base
VANDER_RECOVERY_LINUX=1 python3 -B -m unittest control.test_recovery
PYTHONPATH=../pgdeps VANDER_RECOVERY_PG=18 VANDER_RECOVERY_LINUX=1 pg_virtualenv -t -v 18 python3 -B -m unittest control.test_recovery
PYTHONPATH=../pgdeps pg_virtualenv -t -v 18 python3 -B engineering/v5/rollback.py ../base
python3 -B distribution/accept_vm.py --assets ../dev-assets
```

Observed seven SQLite and seven PG18 passes including four concurrent retire calls, injected audit interruption, replay after reopening and retained disputed work. The separate [rollback exercise](rollback.py) used a synthetic backend on actual PG18. Creation admission was offline during the reader transition. A fresh V3 process drained the unchanged outbox after an expired claim and lost ACK. The current reader replayed the original create and saw the same ID. Observed output:

```json
{"boxes": 1, "held_u": 0, "delivered": 3, "attempts": 4, "pending": 0}
```

This tests an unchanged schema and a stopped writer, with a synthetic abandoned claim. It cannot establish cross-schema compatibility or tenant migration safety. The live controller crash test is a separate SQLite Firecracker case. Keep W03 OPEN.

## Independent review and delivery

A–F and L reviewed the change from f0353d8, replayed both added SQLite cases and found no new material issue. K remains unchanged. G–J and M used a separate clean checkout at b0c7148, completed 27 Python and five TypeScript cases, seven Linux recovery cases, bilingual browser reload, and two real guest journeys through signed install and restore. Seven first-guest readings, 12 shadow microdollars, original receipt retained, both installations removed. New package SHA-256 f018b0de4ae0e02668d532be0757e0230e43e2a6b9deea37a0d8eaadea508030. Compatibility fixture 3182f207cd82e09aa1a580051812e1125714e34a8c3f4b6c71bd50a7216e2c24. The separately added rollback harness is outside the release package. No external endorsement.

Cumulative selection is 260 passing executions and 223 distinct cases. Counts add two new retention tests on both databases to V4. Exclude the standalone reader drill, reviewer duplicates, benchmark and browser runs. These are cross-commit regression totals. Review [V4 findings](../v4/review.md) and [performance](../v4/performance.md) before making any product decision.

## Next executable action

Run the replay above. Extend the PG18 rollback fixture with a populated tenant migration under the restricted login and incompatible-schema refusal before switching the active reader. Preserve old outbox ownership and historical permission scope. Exercise a stale worker at cutover, then rerun the uncached Go mutation gate from W03. Continue R028 wire parity and R029 replica revocation in parallel with prebuilt guest preparation, isolated preview enforcement and local provider/IdP fixtures. The review lists actionable local work. Production sign-off, customer pilots, charges and public launch remain prohibited.
