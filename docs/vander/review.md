# EGM acceptance and remediation

Internal engineering review using [Elephant–Goldfish Model](https://github.com/google/elephant-goldfish-model), installed 0.2.0. No Google participation, approval or external certification. Native fresh conversation contexts, shared machine and possible shared instructions. No assertion of filesystem or host-instruction isolation. Adapted Classic review loop with the complete linked package in scope and autonomous resolution instead of interactive pauses. The principal adjudicated only after independent returns. Reviewers were given the same target, tracked reading boundary and acceptance criteria per round. No proprietary source or grant material in review.

## Round one

[Candidate 766efe7](https://github.com/TheHalfmoon/vander/commit/766efe7a23546923ed3d411d369c4ea6e27c2e0b) · 32 tracked text files. Scope was the full [plan](README.md) and linked technical appendices. Criteria were clean bootstrapping, first implementable task, traceable decisions, credible pricing and explicit evidence gates. The four panels completed independently.

- P · Product, migration and adoption. EGM Zoom Out with zoom-out standard. Windows W00 passed, POSIX manifest discrepancy reproduced. Hold portable handoff.
- R · Runtime, maintenance and performance. Codebase Details with implementation readiness standard. Windows W00 and score arithmetic passed, hold implementation approval.
- T · Trust, operations and licensing. Design Critic with feature-spec standard. Checked graph, API, license references and profile arithmetic. Hold VM integration.
- F · Finance, QA and delivery. Implementation Readiness with its standard. Fresh shallow local checkout of this candidate, Python 3.14.7 and Node 24.19.0. W00 passed and status including ignored files remained clean. Independently reproduced loss and scenario rename error. Conditional offline work only.

All four identified stock Firecracker plus jailer as the strongest rival. Retain the Embed study only inside the day-10 reversal rule. Resolve the apparent schedule conflict in favor of prerequisite safety. Keep later enterprise distribution independent from hosted pilot recovery. Findings grouped below retain original severity. IDs are panel-round-sequence. All 22 were accepted for correction, none contested or waived. Retests reference planning assertions or executable fixtures, never unbuilt service behavior.

|Finding · severity|Frozen evidence in docs/vander and scope|Correction and retest|
|---|---|---|
|P-1-1, R-1-1 · Blocker|build.py 43–45, R005/007. Native sorting broke Linux.|Sort by POSIX relative path, keep LF and use portable TypeScript. Run W00 on both operating systems and reject modified bytes.|
|R-1-2 · Blocker|architecture.md 43–65, R027/030/036. Lost ACK could duplicate a VM.|Persist launch identity, lease claim and investigate ambiguous dispatch before any replay. W04 needs lost ACK, late start and claimant crash proof.|
|T-1-1 · Blocker|orders.md 156–239, R030/039/040. Security could follow boot.|W08 preboot precedes W04, graph assertion enforced. Require signed jail, listener and deny evidence.|
|F-1-1 · Blocker, R-1-4 · Major|handoff.md 20–22, R007/027–032. Task origin, bootstrap and transaction unclear.|Name tests, module owner, migration and transaction-bound hold. Review W03 forbidden task, conflict, denial and rollback fixtures.|
|P-1-2, T-1-2 · Major|product.md 17–38, R028/029/041/044. Issuer absent, secrets replayable.|Provision task and owner, require MFA and fresh membership, redact key, return nonsecret conflict, revoke and reissue. Verify wire and W03 negative cases.|
|P-1-3, F-1-2 · Major|api.json 1049–1085 and journey.py 20–34, R033/044. Receipt and failure path incomplete.|Add task receipt, two attempts and refund. Replay lost deletion ACK, distinct no-storage failure and fractional carry in offline checks.|
|P-1-4 · Major|product.md 33–38, R044–047/065. Unqualified features promised.|Limit pilot to Python seed. W17 requires explicit eligible operations, refusal before spend.|
|P-1-5, F-1-3 · Major|economics.md 9–27, R058–063. Eight hours exceeds TTL.|Label hypothetical, compare 30 minutes and assert TTL and both prices.|
|P-1-6 · Major|orders.md 432–436, R055/070. Cloud depended on offline product.|Remove W15 from common W18 prerequisites, retain Private gate. Validate graph.|
|R-1-3, T-1-3 · Major|README.md 35–36 and architecture.md 16, R004/023–026/030. Unowned early switch.|Supply and security screen exact release paths by day 10 in W01. Repeat clearance on fallback. W06 and W17 still need physical tests.|
|R-1-5, T-1-4, F-1-4 · Major|bench.md 7, inputs.json 26, R039/053/061–065. Label controlled SMT math and wrong qualification cohort.|Explicit CPU basis, five-slot economics and separate signed profiles. Rename and invalid-basis tests, no evidence transfer.|
|T-1-5 · Major|trust.md 20–34, R048/056/066. Recovery deferred too late.|Mandatory hosted W17 drill with stale backup, lost ledger, tombstone and revoked identity. Keep W15 disconnected drills.|
|F-1-5 · Major|model.py 80–84, R007/058. Windows output encoding failed.|Emit UTF-8 bytes. Redirected output equals results.md.|
|F-1-6 · Major|README.md 35–41, R047/065/067. Unachievable timeline and mature gate on pilot.|Calculate longest predecessor effort, reserve contingency, move R067 to W18. Check W06/W17/W10 spans and no invitation by date.|

## Evidence boundaries

Recorded checks include a real isolated PostgreSQL 18 race, eight Python tests, two offline client replays, a self-test of latency statistics, OpenAPI 3.1 schema (2025-09-15), offline Edge at widths 1280/390/320 in both languages and eight negative validation mutations. No live service, VM performance, production settlement, independent security certification, presale evidence or customer tests. Risks remain the pinned VMM, measured watchdog and side channels, provider policy, regional privacy, failover and negative unit economics. Planning and engineering conditional on review. Pilot and commercial HOLD.


## Round two

[Candidate 48e798d](https://github.com/TheHalfmoon/vander/commit/48e798d94b89993a73975c35c56ae4af884cbf76) · 34 tracked text files. Four new independent contexts with the same assignments, standards and criteria. All completed. F ran W00 from a new GitHub clone and reported a clean tree. Principal repeated W00 from a separate readback on Windows and Linux. All ten additional panel findings were Major and accepted. Reviewed changes follow.

|ID and scope|Failure in candidate|Correction and retest|
|---|---|---|
|P-2-1, R-2-3 · R028/029|api.json 828–864. Lost first key made polling revocation impossible.|Owner MFA and synchronous 204, deny until confirmed. W03 lost-first-key sequence, no scoped token.|
|P-2-2, F-2-2 · R033/044|product.md 66, journey.py 32–66. Cross-day rounding, weak identity checks and local-only retry.|One line per UTC day per sandbox. Two DELETE fixture exchanges. Validate unique identities and final usage. Both clients reject wrong task, duplicate sandbox, duplicate day, changed gross and mismatched replay ID.|
|R-2-1, F-2-3 · R004/030/036/044/047|orders.md 161–280. Named checks could pass with no tests.|Explicit test and migration paths, package harnesses, require per-package named test events and failing negative control. Offline validator checks Go fixture destinations.|
|R-2-2, F-2-1 · R027/029/032/033|api.json 991–1005, handoff.md 21. Ambiguous task vs sandbox cap.|Separate immutable task and sandbox limits. W03 and W05 use 140 µUSD initial hold, 250 shared contention case and changed-key conflict.|
|T-2-1 · R028/029|api.json 923–958. No key to agent binding.|Issue against a task, derive agent, test same-project sibling denial on replay and receipts.|
|T-2-2 · R041|api.json 760–825. Preview scope contradicted owner-only policy.|Remove delegated preview, require owner MFA and bound one-use viewer challenge. W17 must test revocation.|

The principal also moved cycle detection ahead of recursive timing estimates so a mutated cycle produces a graph diagnostic. Static contract checks cannot prove future service behavior. No open panel finding is considered closed solely because a command is named.


## Round three

[Candidate 65cd278](https://github.com/TheHalfmoon/vander/commit/65cd2780fcc1ee66a56f65197de68eae6f7891c5) · 34 tracked text files. Three fresh independent retests across affected panels. Design Critic covered product and trust (PT), Codebase Details covered runtime (R), Implementation Readiness covered finance and handoff (F). All completed W00 and independently retained the stock fallback. All seven findings accepted.

|ID and severity|Scope and failure|Correction and retest|
|---|---|---|
|PT-3-1 and F-3-1 · Major|journey.py 14–78 and journey.ts 15–80, R033/044. Wrong lifecycle, cap and reassigned refunds could pass.|Follow created ID through every operation and match exactly one receipt attempt. Check expected daily amounts, task ceiling and refund owner. Both clients rejected eleven corruptions in [offline negative controls](corruption.py).|
|PT-3-2 · Nit|product.md 17, R029. Key before task.|Provision task first in both languages. Check key request includes task.|
|R-3-1 · Major|product.md 64, R027–029. TTL ambiguous.|Acceptance plus requested TTL including pause, no extension. Test the fixture deadline at 600 seconds.|
|R-3-2 and F-3-2 · Major|handoff.md 21 and orders.md 140–183, R027/032. Missing test hold relation and production binding.|Explicit W03 test-only DDL and binding, W05 real Go authorizer and transaction integration path. Reuse rollback and contention cases. No production dispatch with mock.|
|R-3-3 · Major|bench.md 10–11 and orders.md 417, R065. Relative output risked reading stale data.|Use one externally resolved unique absolute path in a future runner with signed digest, named tests and clean-tree checks. Validate both required test paths.|

Run the extra client checks from repository root with `python -B docs/vander/corruption.py`. Each must fail on all mutated fixtures and pass before and after recovery. These are fixture-level regressions only.


## Round four

[Candidate a53ef6f](https://github.com/TheHalfmoon/vander/commit/a53ef6f0b794cac7d2982863b95e0ac11edf4458) · 35 files. Fresh Design Critic (feature standard) and Implementation Readiness (readiness standard) independently reran W00 and checked round-three closure. First clean round at Blocker/Major level. Both retained stock with jailer as fallback. Three Nits accepted.

- H-4-1 · orders.json 140, R032. Separate W05 instructions with punctuation and rebuild.
- PT-4-1 · journey.py 33 and journey.ts 39, R032/044. Check nonnegative spent plus held against cap and require intermediate usage to be nonfinal. Add both mutations.
- PT-4-2 · journey.py 85 and journey.ts 90, R033/044. Remove positional attempt assumption. Test a valid reversed list alongside thirteen rejected corruptions in each client.

These retests verify acceptance of the plan and examples. Actual control service, adapter and PostgreSQL authorizers still require implementation.


## Round five

[Candidate 7b53b10](https://github.com/TheHalfmoon/vander/commit/7b53b10fe79a743aefaaab69a2fca75c0ab52839) · 35 files. Fresh Implementation Readiness reviewer reproduced W00 solely from the handoff in a clean GitHub checkout and reproduced the price, two losses, initial hold and all client checks. All round-four items closed. Fresh Design Critic found two further issues. Both accepted. This round did not count as clean. Continue bounded independent retests under the autonomous remediation mandate beyond the standard five rounds.

- PT-5-1 · Major, R005/032/044, journey.py 33–36,85–94 and journey.ts 39–42,92–102. Shared headroom must include the first attempt's 56 gross. Preserve interim sample. Test 49,887 held accepted and 49,888 rejected at 57 spent against 50,000 total.
- PT-5-2 · Nit, R005/044, same clients and verify.py. Compare cumulative units and gross across the two samples. Reject a consistent 171 interim debit followed by a 114 final.

The full fixture test now has fifteen negative cases per client, plus baseline recovery, valid reordering and exact shared cap. No integration test uses these fixtures as proof of production ledger enforcement.


## Bound decision · rounds six and seven

[Reviewed commit 45b6845](https://github.com/TheHalfmoon/vander/commit/45b684574a62b53171be38e810ba1abab27601ad) is the frozen scope for both rounds. Preflight read all 35 tracked text files, including the 55-line master index, before each dispatch. Review scope narrowed to the outstanding shared-cap and monotonic-counter fixes, affected examples, W00 and offline handoff. No unbuilt subsystem was certified.

1. Fresh Design Critic using the feature-spec standard passed W00 and independently exercised both boundary values, reversed attempts, debit regression and separate counter regressions in both clients and the wire validator. No material finding.
2. Fresh Implementation Readiness reviewer using its standard started from the GitHub branch with only repository instructions, verified the exact SHA, ran W00 on Windows with Python 3.14.7 and Node 24.19.0, observed clean status before and after, ran all fifteen corruptions per client plus positive controls and reproduced the W16 figures. No material finding. Two consecutive clean retests of the revised scope. The strongest fallback remains stock Firecracker with jailer.

The principal also ran W00 and the receipt suite on Windows and Linux under WSL2 with Python 3.14.4 and Node 22.22.1 on the Linux side. Confirmed signed-off scope only for planning replay. Verified 161 pinned paths against upstream trees and 48 symbol anchors against blob-checked source samples. Executed negative controls for duplicate IDs, circular dependencies, omitted fields, schema references, price, dashboard, links and manifest. Separate PostgreSQL and preflight outcomes are in the [protocol record](bench.md). No live KVM result.

|Dimension|Decision|Reason or boundary|
|---|---|---|
|Planning|CONDITIONAL GO|Use this version for the bounded study. Supplier eligibility, artifact verification and prices must be rechecked at execution.|
|Engineering|CONDITIONAL GO|Start W00 and W03 mocks. W01, W02 and W08 gate all VM starts. No production dispatch with mock authorization.|
|Pilot|HOLD|Missing isolation, signed supply chain, real metering, stop, recovery and independent operational evidence.|
|Commercial|HOLD|Negative contribution in the target scenario. No matched paid jobs, validated repeat demand, processor, legal or regional clearance.|

**Accounting.** 71/71 grouped requirements dispositioned (31 recorded, 15 planned, 13 evidence gates, 12 deferred). 71/71 link to a design or evidence file and a work order with owner, rationale, dependencies and named verification. Counts refer to the normalized register and do not score product completion or independently prove the absence of omissions. 44/44 panel findings dispositioned (22 + 10 + 7 + 3 + 2). All were accepted and addressed at planning or fixture scope. Two further clean retests completed. No known material correctable planning issue remains in reviewed scope. Production tests, procurement and approval triggers remain open.

**Change boundary.** Only this review record and its regenerated manifest entry follow the reviewed commit. Verify with `git diff --name-only 45b684574a62b53171be38e810ba1abab27601ad HEAD` in a checkout containing both commits. Any further substantive edit reopens the affected review. [Pull request](https://github.com/TheHalfmoon/vander/pull/1) is the delivery record. Readback and local cleanup receipts necessarily follow publication.
