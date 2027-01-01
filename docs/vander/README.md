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

The controlling dependency chain is W00 → W03 → W08 → W04 → W06 → W07 → W17 → W10. W01 and W02 run alongside W03 and also gate W08. W05 ledger and W09 clients start against mocks after W03, W06 needs W05 and W17 needs W09. W16 is independent after W00. W03 uses a standard-library mock until W01 approves a driver. A delay in driver clearance postpones integration. No real worker starts under the mock. V labels group features, not dates. W17 qualifies the controlled pilot including hosted recovery, repeated per enabled profile. R067 mature observation and commercial comparison belong to W18.

|Calendar window|Target and owner|Boundary|
|---|---|---|
|Days 1–10|QA W00. Supply and infra W01–02. Control W03 starts with mock tenant, Finance W16. By day 10 require a signed release-path screen or switch candidate and repeat clearance.|Static feasibility only. Any missing control defers VM work.|
|Days 11–30|Complete identity mock and begin W08 preboot policy, W05 competing reservation tests and W09 client mocks. Aim for a synthetic single-host transaction and shadow meter with no guest.|An actual VM slice in month one would require cleared artifacts, eligible host and compressed critical path. Do not commit to that date.|
|Days 31–60|After W08, runtime W04 lab boot, infrastructure W06 watchdog when eligible. Simulate prepaid and abuse cases. Rehearse the five-developer script against mocks, preview and signed templates disabled pending evidence.|No invitation or payment. Remain in the simulator on missing prerequisites.|
|Days 61–90|Target metered lifecycle and W07 sleep. Prepare W17 profile capture and hosted recovery. Product drafts a fair comparison, card gate and outreach plan. W19 only if capacity remains.|No external benchmark, outreach or activation. Move unfinished work intact.|
|After day 90|Complete W17 then W10 only with separate approval. Later V5 W11–13 optional, V6 W14, V7 W15, V8 repeat W17, V9 W18. Cloud does not depend on disconnected distribution.|Re-estimate after pilot. Allow at least two further quarters for a qualified subset, including the availability window. No full-product date.|

Staff assumption five full-time engineers across runtime, infrastructure and security, control, ledger and client/QA, with fractional product, finance, legal, supply and independent security review. One owner on each serial activity. Infrastructure sequences W02, W08 and W06. Control, ledger and DX can work concurrently. Twenty working days/month at 70% delivery gives 70 engineer-days/month. Sum order ranges along the longest predecessor path and multiply by 1.25 contingency / 0.70 availability. Through W06 this gives 23.5–38 effort days or roughly 42–68 working days. Through W17 it gives 36.5–61 or 65–109 working days. Through W10 it gives 41.5–69 or 74–124 working days. These are capacity estimates excluding outside lead times, fallback and failed gates. Do not book participants against the lower bound. No purchasing, customer data, activation, deployment or outreach in this plan.

## Reproduce and resume

Repository started from public main `764ff33a67f0d2fe5642112630cbb16d6e14699a`, one README, no repository instructions or open PR detected at intake. Push access verified. Work branch `astra/vander-master-plan-v1`. Preserve history and review the diff before merge. Use [clean checkout instructions](handoff.md). Resume at the first unmet order prerequisite, never mark operational gates passed from a report alone.

Offline from repository root with Python 3.11+ and Node 22.18+ LTS or 24+ on PATH, no package installation or network needed.

```sh
python -B docs/vander/verify.py
```

Use python3 where applicable. For maintainers only, edit the registers or [view template](view.txt), then `python -B docs/vander/build.py` and verify. Preserve LF bytes. Review changed outputs before accepting any new manifest. SHA-256 covers .gitattributes, the root README and all files here except the manifest itself and interpreter bytecode caches. The Git commit binds the manifest. The dashboard needs no server, external scripts or network. Open the checked-out HTML file in a browser. Links point to neighboring evidence files.

Publication checklist for maintainers. Use a unique small temporary root with a measured free-space baseline, ownership ledger and 600 MiB ceiling. Review all content for rights, private identifiers, credential patterns and unintended artifacts. Push normal commits to the work branch only. Read back a fresh branch checkout, compare commit, tree and manifest bytes, verify links and run W00. Check stashes, untracked and ignored paths, worktrees, LFS pointers and unpushed commits before removing only verified disposable roots. Retain anything uncertain. Remote receipt and observed disk delta belong outside the commit they verify.
