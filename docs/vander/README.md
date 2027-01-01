# Vander Master Plan V1

1 January 2027 · Decision memo and execution index · [Offline dashboard](dashboard.html) · [Acceptance review](review.md)

**Authorize a bounded engineering study. Hold the customer pilot and sales.** The first product is a Linux computer that can finish an agent's job within an explicit spending ceiling. Prove a file, permitted package, command, memory-preserving sleep and reconciled receipt on one host. Start with developers running coding agents. Treat willingness to pay as an open question.

Use a small Go policy API and PostgreSQL in front of one private E2B Embed lab cell. Test the actual VM boundary before reuse. Switch to stock Firecracker with jailer if the custom runtime, launch hook or telemetry cannot be cleared. Nightona provides useful product behavior, but its inspected Docker executor refuses pause. Keeping two control planes would leave two owners for placement and recovery.

The illustrative eight-hour job costs **USD 0.356**. Even at full occupancy the 13-slot scenario loses USD 39.70/month before salaries. With only physical cores and four reserved, five slots lose USD 276.19. Do not promise a discount, margin, launch date or residency. The differentiation worth testing is enforceable spending per completed task with clear receipts.

### ملخص المؤسس

ابدأ بإثبات تقني محدود على جهاز لينكس واحد. الأولوية لمنع تجاوز ميزانية المهمة وإثبات العزل واستئناف الجلسة. تبلغ كلفة المثال ٠٫٣٥٦ دولار، لكن التسعير المقترح قد يسبب خسارة حتى عند اكتمال الإشغال. لا تبدأ تجربة العملاء أو التحصيل قبل التحقق من مصدر مكونات التشغيل وقياسات الأمان والجدوى المالية. [لوحة المتابعة](dashboard.html) تعمل محلياً وتدعم العربية.

## How to use this plan

|Decision|Source of truth|
|---|---|
|Who will pay and what the first task looks like|[Product and compatibility](product.md) · [API](api.json) · [Example trace](journey.json)|
|Which code is reusable|[Execution paths](rea.md) · [Pinned sources, tests and rights](sources.md)|
|Who owns state, money and failures|[Decisions and contracts](architecture.md) · [Trust and operations](trust.md)|
|When the economics fail|[Price evidence](economics.md) · [Scenarios](results.md) · [Inputs](inputs.json) · [Simulator](model.py)|
|What requires actual hardware|[Protocols](bench.md) · [Evaluator](bench.py) · [PostgreSQL race](race.sh)|
|What to implement first|[W00](orders.md#w00) · [Execution brief](handoff.md) · [Dependency graph](orders.md#dependency-graph)|
|How to audit completion|[Requirements](requirements.json) · [Orders](orders.json) · [Decisions](decision.json) · [Checks](verify.py) · [Hashes](manifest.txt)|

Machine-readable requirements join work orders by order ID. Each row inherits the order's dependencies, owner, rationale, timing, constraints and acceptance test. Recorded means analysis or a named fixture exists, planned is future work, gate requires evidence, deferred waits for the stated trigger. References to future behavior are design targets. Coverage is not implementation progress. Review records control release decisions if statuses disagree.

## Detailed Implementation Plan

W00 → W03 → W04 and W05 → W06 → W07 → W17 → W10 is the integration path. W01 and W02 also block W04. W08 policy and W09 clients start against mocks after W03. W16 runs alongside them. W17 needs all three of W07/W08/W09. V labels describe capabilities, not calendar sequence. W17 first qualifies a synthetic pilot slice. Repeat it for later capabilities before enabling them. Keep new feature flags off by default.

|Window|Owned deliverable|Exit or contingency|
|---|---|---|
|Days 1–10|QA runs W00. Supply and infrastructure resolve W01–02. Control and ledger implement W03 then W05. Finance completes W16.|By day 10 require artifact proof and eligible host or record fallback, schedule slip and no VM claims.|
|Days 11–30|Runtime W04, infrastructure W06, API/security W08 deny-only baseline. DX W09 replay. Target one synthetic Linux task, signed host samples and closure.|Prove create → permitted execution → fenced delete and receipt. If unproved, keep a mock-only integration and move dates.|
|Days 31–60|W07 sleep, W08 preview and abuse drills, W09 Node and clients. Complete prepaid simulation, then W17. Prepare W10 for five opt-in developers.|Invitation is conditional on independent evidence and additional approval. Until then dry runs only.|
|Days 61–90|W10 learning review if eligible, W19 parity subset, repeat W16 with retries, draft fair comparison and card-gated onboarding decision.|Public benchmark, outreach, collection and launch stay closed. No buyer evidence means continue discovery or stop.|
|After day 90|V5 W11–13 optional, V6 W14, V7 W15, V8 repeat W17, V9 W18.|Re-estimate after pilot. Expect at least two additional quarters for a qualified subset, plus the availability observation window. No promised full-product date.|

Staff assumption five full-time engineers across runtime, infrastructure/security, control, ledger and client/QA, with fractional product, finance, legal and independent security review. Twenty working days per month, 70% delivery capacity gives 70 engineer-days/month. Reserve 25% contingency for integration and procurement delay. W04 → W06 alone can consume 22 serial days. Month one is a stretch target. Avoid adding concurrent V5 tracks until measured capacity remains. No purchasing, customer data, payment activation, deployment or external outreach in this plan.

## Reproduce and resume

Repository started from public main `764ff33a67f0d2fe5642112630cbb16d6e14699a`, one README, no repository instructions or open PR detected at intake. Push access verified. Work branch `astra/vander-master-plan-v1`. Preserve history and review the diff before merge. Use [clean checkout instructions](handoff.md). Resume at the first unmet order prerequisite, never mark operational gates passed from a report alone.

Offline from repository root with Python 3.11+ and Node 24 on PATH, no package installation or network needed.

```sh
python -B docs/vander/verify.py
```

Use python3 where applicable. For maintainers only, edit the registers or [view template](view.txt), then `python -B docs/vander/build.py` and verify. Preserve LF bytes. Review changed outputs before accepting any new manifest. SHA-256 covers .gitattributes, the root README and all files here except the manifest itself and interpreter bytecode caches. The Git commit binds the manifest. The dashboard needs no server, external scripts or network. Open the checked-out HTML file in a browser. Links point to neighboring evidence files.

Publication checklist for maintainers. Use a unique small temporary root with a measured free-space baseline, ownership ledger and 600 MiB ceiling. Review all content for rights, private identifiers, credential patterns and unintended artifacts. Push normal commits to the work branch only. Read back a fresh branch checkout, compare commit, tree and manifest bytes, verify links and run W00. Check stashes, untracked and ignored paths, worktrees, LFS pointers and unpushed commits before removing only verified disposable roots. Retain anything uncertain. Remote receipt and observed disk delta belong outside the commit they verify.
