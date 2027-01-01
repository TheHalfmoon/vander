# What a developer buys

A bounded Linux computer for one agent task. Sell predictable termination and an explainable receipt. Compute discounts alone fail for small-resident-memory jobs. No customer interviews, conversion, product-market fit or launch claim. First approve a synthetic internal slice, then invite five consenting developers only after the pilot gate and separate authorization.

|Job to test|Outcome and acceptance hypothesis|Release|
|---|---|---|
|Coding agent applies a patch during model waits|Tests pass, same process resumes, no charge beyond cap. Four of five developers reach first safe command unaided within ten minutes, three repeat within seven days.|Cloud pilot|
|App builder shows a temporary preview|Owner can open a served page, revoked or wrong project cannot, auto-cleanup releases balance.|Cloud pilot|
|Startup runs a team of agents|Concurrent tasks cannot double-spend prepaid funds. Finance can reconcile each attempt.|Cloud pilot|
|Data team processes sensitive input|Require locality, verified purge, import limits and private dependency mirrors. No real records during qualification.|V7 private|
|Model evaluation and RL compare branches|Reproducible, isolated sibling seeds and equal scoring environment. Validate cost per completed episode before offering throughput.|V5 research, V6 density|

Measure first key to verified echo, cleanup success, p95 wait, dollars per accepted diff, support minutes and exit survey reason. Stop expansion for a cap breach, cross-tenant signal or <3 repeat users. If teams prefer to operate infrastructure, prioritize the self-hosted runner with receipts.

## First experience

Five-line **illustrative future SDK** after provisioning the task, issuing its scoped key through the owner console and setting VANDER_KEY from a secret store. Context exit terminates, polls receipt and reports cleanup failure with recoverable operation ID.

```python
from vander import Sandbox
with Sandbox.open(task="demo-task", template="python-v1", budget_u=50_000) as box:
    box.write("hello.py", "print('ok')")
    print(box.run(["python", "hello.py"], timeout_s=10).stdout)
    print(box.usage())
```

Today run `python -B journey.py` and `node journey.ts` here. [Python](journey.py) and [TypeScript](journey.ts) replay the same [fixture](journey.json) through issue, create, file, offline wheel install, command, output, usage, pause, resume and deletion, and inject timeout with cleanup. A 114 µUSD usage result and distinct 28 µUSD [pre-pause failure](failure.json) with zero storage test shape and arithmetic. No command executes or network call occurs. Actual SDK behavior, token exchange, error cleanup and memory retention require qualification.

### Wire rules for implementers

[OpenAPI 3.1](api.json) is proposed. Opaque IDs, TLS, bearer scope plus organization membership. Project owner is the only key issuer, using an existing authenticated MFA session with project membership. The authorized deployment administrator seeds the project, owner, agent and task by a reviewed provisioning migration. The signed-in owner sees the task ID on the key screen and passes it with the scoped key by a separate secure channel. The issuance request includes the selected task ID. Resolve immutable ancestry and store org/project/agent/task on the key. Check exact live membership and binding on every access, replay, cancellation, usage and receipt. A different task even in this project returns 404 before lookup effects or reservation. Require a new key for each task. Clients never supply organization ancestry. Validate the chain before any hold. Reject unknown or foreign tasks with 404. Show raw secret once. Resolve server-owned task by ID. A 202 returns stable operation ID and resource ID even if not ready. Poll until succeeded or failed, then GET resource. Retry with same key for timeouts/429/503, observe Retry-After, 30 s budget. Recheck current membership and scope first, including on duplicate requests. For key issuance store only digest and nonsecret key ID. An authorized duplicate returns 409 KEY_ALREADY_ISSUED with key ID, never the secret. On lost response repeat with the same idempotency key to recover key ID, revoke by ID with owner MFA, then reissue with a fresh idempotency key. DELETE /v1/keys/{key} returns 204 only when all admission points enforce revocation, no scoped key or poll needed. On uncertainty deny use, return 503 and retry the same revocation. Require fresh membership for every retry. Reject a different project with 404. After role removal return 403. For other actions replay normalized body and precondition before checking current revision, bind principal and path for 48h, return original operation including failure or 409 on hash conflict. Persist create key locally before send, recover lost ID by replay. Client deadline does not imply cancellation. DELETE even on failure and persist cleanup token until final receipt. Server TTL is the backstop.

If-Match is a quoted decimal Box revision. Revision changes for lifecycle ownership transitions, not ordinary file content. Serialize conflicting file writes, replace atomically under a fixed workspace, no absolute paths, traversal or symlink escape. Pilot UTF-8 ≤64 KiB. Binary chunks require a subsequent V4 interface revision. For SSE each data field contains a JSON Frame, after=0 initially, increment by seq, no duplicate output, exit_code integer only on exit. 410 on expired cursor. Structured errors carry code, request_id and retryable. 400 malformed, 401 invalid, 403 missing scope, 404 hidden, 409 conflict/incompatible restore, 412 stale revision, 422 policy or budget exhausted, 429 rate/capacity and 503 transient or meter unavailable. Denial must never create unreserved work.

### Release boundary

- **V1–V3 lab**. One Python template, scoped keys, task hierarchy, ledger, file read/write, bounded process and exit streams, env allowlist, brokered secrets, quotas, offline packages, deny internet, manual pause/resume. Smart Sleep and Budget Guard follow the [state and money rules](architecture.md). No hidden free-idle promise.
- **V4 controlled Cloud pilot**. Python-only seed, CLI and Python/TS parity, signed network allow/deny policies, preview, logs, prepaid simulation, organizations with owner/operator/viewer roles. Console only keys, balance, budgets, status and usage. Later V4 adds Node, binary chunks, interactive PTY with resize and detach, signal by owned process ID and MCP opt-in after scoped tool tests, file/read, run and stop only, no key issuance, arbitrary host paths or ambient shell privileges. No paid activation.
- **V5**. Checkpoint forks, test seeds, Chromium and Playwright with per-session VM, redacted screenshots and remote streaming. Separate Linux GUI image. View-only by default, time-limited consented human control, explicit recording opt-in, visible indicator and immutable audit. Independent secure Dockerfile build workers and encrypted single-writer volumes. No credential-bearing parent forks.
- **V6–V7**. Multi-host Cloud after load and margin gates. Vander Self-Hosted ships signed single-cell installer, policy, upgrade and recovery tests, BYOC adds customer account roles, Private adds dedicated boundary, SSO, audit export, private networking, offline package mirrors, backup/restore and deletion attestations. No offline service until disconnected drills.
- **V8–V9**. Independent qualification then separately approved, region-limited release. No GPU, Windows/macOS, extra regions or expanded console without ≥3 qualified paying requests for the feature, staffing and positive margin.

### Compatibility and optional integration

Use pinned [SDK sources](sources.md). E2B Python 2.68.1 and JS 2.68.0 create → create with explicit task/cap, connect → inspect or paid explicit resume, pause → stateful pause, kill → terminate. Daytona v0.190.0 generated API baseline and Nightona inspected head as separate fixtures. Map create from approved snapshot, exec, files and delete only. Stop/archive is not memory pause. Reject silent credential import, unsupported image/network options, public links, background keepalive and unbounded jobs with UnsupportedFeature before spending. Capture request/response, exit codes, timeout units, error and replay golden fixtures per version. Run positive and negative tests against version-pinned clients in isolated CI, publish a version matrix only after passing. No drop-in compatibility claim.

Standalone alternatives for all optional consumers. Each uses a separate service identity, task cap, idempotency key, allowlisted callback and redacted audit. No dependency on any existing private codebase.

|Consumer role|Contract and constraint|Standalone|
|---|---|---|
|Workspace, per-agent computer|Create one scoped task, file diff export, explicit stop|CLI plus project key|
|Desktop controller, authorized analysis|Consent grant or signed synthetic input manifest, never host shell|Read-only browser, isolated test fixture|
|Fleet, private network|Drain lease and signed route intent only, no lateral control|Operator drain tool and static deny gateway|
|Analytics, observability|Redacted aggregate event v1 (opaque job, status, duration, µUSD), no payloads|SQL summaries, local metrics|
|Automation and scheduled jobs|Bounded queue delivery ID, deadline, no credential inheritance|CLI with scheduler and idempotent retry|
|Qualified private deployment|Synthetic-only corpus, region policy, audit and erasure test|Disconnected single cell or exclude|

## Arabic onboarding

أنشئ المهمة أولاً ثم أصدر مفتاحاً محدود الصلاحيات، وحدد سقف تكلفة المهمة قبل التشغيل. تُحسب الذاكرة ما دام الجهاز يعمل حتى عند الخمول. يُوقف التعليق رسوم التشغيل بعد تحرير الذاكرة وقد تُحتسب رسوم تخزين معلنة. راجع الإيصال النهائي بعد الإنهاء. لا تستخدم بيانات حساسة في التجربة.

### Eligibility and receipts

Preview issuance and exchange require the same current project owner via MFA session, never a delegated scope. Exchange at the authenticated control origin, redirect with a single-use audience ticket bound to the owner browser challenge on the isolated viewer origin, then consume once and clear the URL. Never forward owner credentials to the guest. Start with the Python seed, bounded UTF-8 files, foreground commands, explicit pause and owner-only preview. PTY, binary chunks, signals, Node, fork and MCP remain disabled unless separately specified and requalified. W17 binds each enabled operation and template to a signed manifest. Refuse unsupported verbs or an unqualified template before reservation even if listed in the API. The server sets expires_at once at acceptance plus requested ttl_s (30–3,600 seconds), including pause. Neither replay nor resume extends it. For the 600 s fixture, reject dispatch at acceptance + 600 s even if replayed at +590 s. Expiry cancels work, revokes access and disposes any unretained state. Storage beyond TTL requires separate explicit consent and hold.

After DELETE replay the original key on lost acknowledgement, poll until terminated and fetch GET /v1/tasks/{task}/receipt using a scoped read key. Each attempt has a distinct sandbox ID. Return a final receipt only after all holds resolve, otherwise 409 RECEIPT_PENDING. Immutable receipt version and signed adjustments allow reconciliation of total gross, refunds, absorbed costs and sub-micro residual. Each sandbox lists one line per UTC day. Accumulate unrounded grants within that day and floor at day close or termination, dropping residual dust at that boundary. Month rollover is also a day boundary. The receipt is sequential. The first attempt is already closed when the second starts. Its gross still consumes task headroom even after refund. At interim spent 57, prior gross 56 and cap 50,000, held 49,887 exactly fits and 49,888 fails. Compare interim and final counters within the same sandbox. Concurrent authorizations require authoritative ledger checks independently. The first fixture attempt spans midnight, so two 28.5 µUSD intervals settle at 56 in total, refunded in full. Those intervals in one day would cost 57. The second attempt includes storage and costs 114. Usage.spent_u is the gross to date for this sandbox. The receipt uses one day line per sandbox, unique sandbox IDs and one task. Compare gross and units against final usage before netting refunds. Pilot task and plan are USD only. Residual numerator uses denominator 1024 × 3,600,000,000. Both offline clients check the [two-attempt receipt](receipt.json).
