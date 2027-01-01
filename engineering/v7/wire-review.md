# R028 independent readiness review

Reviewed commit 3424a909900512c8d1b0a8266569d142b4788f5d against parent ad61ffeeeb0c49539aa3c5e59fb35a63e961b45f. The nine committed paths matched the review scope and the commit diff passed git diff --check. I reran all 38 targeted tests below from an isolated git archive of this commit on Windows to exclude pending identity changes.

**A, fully accepted for local API and transport parity after fixes.** No outstanding findings in the reviewed scope. Windows Python 3.14.7 and Node 24.19.0 passed 10 control.test_wire cases, 18 Python client cases and 10 TypeScript cases. Scoped git diff --check passed.

- **Major, resolved.** clients/mcp_stdio.py lines 90–154 discarded partial events when no progress token was present but instructed callers to resume after the missing frame. I reproduced the loss and confirmed both events and run now return frame 1 alongside the deadline and cursor.
- **Major, resolved.** clients/mcp_stdio.py lines 23–90 and clients/vander.py lines 310–354 lacked explicit replay options for key mutations. I verified identical MCP start responses after replay with the original key and revision. MCP cancellation and stop each replayed through the CLI with the same response.
- **Major, resolved.** control/wire.py lines 201–208 discarded blank query parameters. Three formerly accepted requests including /v1/system?foo=&foo= now return JSON HTTP 400. Keep blank values during parsing and validate before dispatch.
- **Major, resolved.** clients/vander.ts lines 153–198 omitted the cursor on stream opening failures. The new non-SSE regression test passes with the original cursor.

The local HTTP suite exercises the served contract, malformed input and backend output, one-time credential recovery, and four clients losing a committed acknowledgement then timing out after one frame. Each leaves one pending job, disconnects, cancels and resumes at the next sequence. The Linux queue runs without workers for deterministic cancellation. This review makes no guest execution or deployment claim.
