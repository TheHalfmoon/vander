# Engineering review · second implementation round

Decision on [74768466e3db4a2665524beaeaffc66c83bb8cfb](https://github.com/TheHalfmoon/vander/commit/74768466e3db4a2665524beaeaffc66c83bb8cfb). Conditional GO only for local development with trusted synthetic inputs. Retain all ten product holds. No Google participation or endorsement.

## Method

Applied EGM design critique, implementation readiness and commercial review across seven panels with three independent fresh-context reviewers. Earlier implementation owners worked separately on Linux, Firecracker, console and integration. The initial review compared [e318ec8](https://github.com/TheHalfmoon/vander/commit/e318ec86fbf7739bcae3b4d3e6d78be4312f63ba) while other changes were in progress. Findings were checked against Git objects. Retests used frozen [8170dd7](https://github.com/TheHalfmoon/vander/commit/8170dd797d55d2976e018cbf74c5435309ad9a45), then [1873cf2](https://github.com/TheHalfmoon/vander/commit/1873cf28c1baa1726174906029afd26a645cb197) for PostgreSQL reuse and the final implementation above for outage recovery. Independent reviewers examined the final delta. No outside audit, provider, customer or paid activity.

## Local corrections

Ten distinct findings closed in the local scope. Severity reflects impact in the intended development environment.

|ID and severity|Panel and requirement|Defect and correction|Regression or verification|
|---|---|---|---|
|01 Major|2,3 · R027 R036|[Jobs](../control/jobs.py) could release before reaping. Persist launch intent, fence before spawn, hold STOPPING and quarantine unknown death.|Delayed worker in test_fence_before_release. Reservation held until worker returns. Independent local retest.|
|02 Major|2 · R028|[Cancel](../control/service.py) reported success while polling reported failure. Use shared serialization and stable replay.|test_cancel_and_deny checks replay, pending transition and final state.|
|03 Major|4 · R032|PostgreSQL parsed the alert LIKE wildcard as a placeholder. Bind the pattern.|test_alert_and_queue_bound checks threshold on restricted login and SQLite.|
|04 Major|1,2 · R027|32 requests could wait behind a single worker beyond queue expiry. Admit at most two and return retryable saturation.|Two admissions and one refused in the same test. No latency guarantee.|
|05 Major|5 · R028 R029|[Browser](../web/app.js) retried ambiguous mutations with different IDs. Retain request digest and original ID, recover and revoke lost keys.|[Edge journey](../web/accept.py) drops acknowledgements and checks a single reservation. Memory-only recovery within the tab.|
|06 Major|5 · R028 R045|[TypeScript](../clients/vander.ts) refetched changed revisions on manual replay. Allow explicit original revision.|Node lost-acknowledgement case. Caller must retain revision and key.|
|07 Major|5 · R051|Console advertised forks without scope or action. Add scope and confirmation with working copy.|Edge exercises fork, isolated workspace and final receipt.|
|08 Minor|7 · R007|[Quickstart](../README.md) pointed to the older branch. Name the continuation.|Independent package review.|
|09 Minor|3 · R029|[Team example](v2.md) used a disallowed underscore in a request ID. Use request-001.|Independent source recheck and team tests.|
|10 Major|1,3 · R027 R054|[HTTP server](../control/__main__.py) could exit on sweep timeout. Keep retrying and reject new API requests until the next successful sweep.|Three operator tests passed, including injected timeout and recovery. A closed connection differs from a real infrastructure outage.|

## Remaining release blockers

- **Panels 1–3**. The [hardware report](../supply/hardware.md) and [source registry](../docs/vander/sources.md) retain VM provenance and admission gates. No approved guest, host enrollment, independent fence, tenant egress, credential broker, or production mutation transport. Unknown dispatched work stays quarantined. The worker can enforce a local timeout but cannot prove guest death independently. Real incident response, long-running contention and hardware benchmarks remain unverified.
- **Panel 4**. Signed exports check local arithmetic. Peak RSS is a proxy, storage has no continuous debit and one synthetic wallet mapping lacks a real processor and post-import refund synchronization. All 60 benchmark shadow charges, 99 percentile values and three throughput calculations were independently reproduced. No commercial evidence of actual paid success cost or demand.
- **Panel 5**. Live streams for fixed commands, local forms and text forks remain bounded. No PTY, guest desktop, general packages, retained memory snapshot or authenticated preview.
- **Panels 6–7**. The [BYOC operator](../byoc/README.md) handles signed inert artifacts. No provider IAM, production deployment, live revocation service, audit vault, disconnected dependency provisioning or hosted disaster recovery. Independent reviewer installed from a separate checkout, matched 136 files and passed installed W00, three operator tests, both SDK journeys and browser acceptance. The package was rebuilt at every reviewed milestone. Final archive SHA-256 `3e0e73244b68eb9497537ff0c7e0a17a2219f1bed5639d9e588ca17ed23aab51`. Reproduce with [distribution instructions](../distribution/README.md) on the reviewed implementation SHA. The zip is an allowlisted source subset, with no binaries, data, secrets or dependencies included.
