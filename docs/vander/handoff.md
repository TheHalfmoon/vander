# Antigravity execution brief

**Start at W00.** This checkout is a planning package. The executable exercise does not install a product. Obtain Git, Python 3.11+ with standard library and Node 22.18+ LTS or 24+. Use an empty parent directory. No account, Docker, compiler, credentials, VM or package registry needed for offline replay.

```sh
git -c core.autocrlf=false clone --depth 1 --single-branch --branch astra/vander-master-plan-v1 https://github.com/TheHalfmoon/vander.git vander-study
cd vander-study
git rev-parse HEAD
git status --porcelain
python -B docs/vander/verify.py
git status --porcelain
```

Use python3 if that is the local name. With no network start from a clean pre-supplied tree with LF line endings and run the Python command alone. Record SHA when available. Expect no status changes and PASS with 71 requirements, 20 orders, 17 API operations, 14 mixes, 8 tests, two fixture replays and checks on latency evaluator, links, generated views and manifest. Do not regenerate to bypass a failure. Open [orders](orders.md#w00) and record the failing gate. Optional database and device probes have separate [prerequisites](bench.md).

## Tomorrow's first engineering change

After W00, branch from a reviewed commit. Assign W03 to control while supply checks W01, infrastructure checks W02 and finance reruns W16. No product code, host installer or approved runtime is included. All following destinations and commands are **future**.

1. W03 owns the shared module at the start of day one. With an approved Go toolchain record the version, run `go mod init github.com/TheHalfmoon/vander` only if go.mod is absent. Commit go.mod in the integration branch before dependent Go checks. W01 uses a standalone Python inventory fixture and can start independently. Create control/operations_test.go with a fake host counting launches and an in-memory operation store. First test a duplicate scoped POST and conflicting replay against [wire schemas](api.json). Expect compile failure until control/operations.go defines Operation and ReserveCreate(ctx, principal, request, key). Test `go test ./control -run TestOperation -count=1`.
2. Build only the no-side-effect transaction layer. Seed org, project, owner, operator, agent and opaque task in the test migration fixture. Resolve the supplied task under the authenticated project and agent, normalize and hash request, compare idempotency key, call Reserve(tx, task, epoch, amount, holdKey) through a fake same-transaction authorizer reserving exactly 140 µUSD against both the requested sandbox ceiling and immutable task plus ancestors per the pilot budget rules that can stage a hold or deny without side effects. Stage sandbox, operation, hold and outbox in that transaction. Only a single commit makes them visible. Rollback or denial leaves zero new rows across all four. W05 substitutes the real ledger before dispatch. A fake dispatcher must see no real VM and at most one synthetic start. Distinguish duplicate success, conflict 409, forbidden 403 and cross-project 404. After W01 approves the driver, add control/migrations/001_identity.sql and disposable PG tests including forbidden task lookup, concurrent duplicate/conflicting keys, budget denial and crash immediately before commit. Test same-project sibling task denial on create, duplicate replay and receipt under the minted key. Run the 250 µUSD task contention case, 139 rejection, duplicate replay after close and synchronous MFA-key revocation without a scoped key. Verify no orphan rows and no real host calls. Use a maintained pinned PostgreSQL driver only after origin review.
3. Submit test output, schema compatibility check, redacted trace and rollback demonstration to independent review. Abort on invariant failure. Do not enable dispatch until W04–W06 authorize it. Security owns deny by default even on internal integration. See [architecture](architecture.md), [trust](trust.md) and [review](review.md). No paid or external activity derives authority from this brief.

Store evidence outside the source tree with commit, command, UTC time, test profile, failed attempts, decision, reviewer role and digest. Share sanitized summaries only. Update the mapped requirement and regenerate views when status changes. Never copy private repositories or unverified VMM artifacts into a release.
