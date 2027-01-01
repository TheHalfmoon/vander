# R028 | Live loopback wire contract

The running service publishes OpenAPI 3.1 at GET /openapi.json. API version 1.2.0 keeps the /v1 routes and derives the document from the [planning schema](../../docs/vander/api.json) and the selected backend. Fetch it from the same port as the API. The [wire implementation](../../control/wire.py) supplies the route table, header and body rules, response checks and stream frame schemas. All 28 operations use this table. The service uses the Python standard library. The tests independently check the served contract with Draft 2020-12 validators.

## Request and response boundaries

Send a single bearer credential and at most 400000 bytes of UTF-8 JSON. Send bodies only where declared. Mutation keys use 1 to 128 visible ASCII characters without whitespace. Preserve the original quoted If-Match on revision-sensitive requests. Repeated headers, undeclared query parameters, blank cursors, duplicate JSON fields and invalid request shapes fail before dispatch. The service also enforces state, scope, file byte limits and backend policies. Preview remains disabled with 422 for a valid operator request.

The handler checks JSON results, empty 204 replies, error envelopes and each new batch of SSE frames before transmission. A schema failure before response headers produces 503 INVALID_RESPONSE without the offending data. A failure after SSE headers closes the stream. An issued secret can be delivered only once. After a lost response, repeating the identical issue request returns 409 KEY_ALREADY_ISSUED with the credential ID. Revoke it before starting another issuance.

## Deadlines and retries

Python accepts a deadline_ms keyword and TypeScript accepts milliseconds as the third Client argument. The Python SDK, CLI and MCP server also read VANDER_DEADLINE_MS. The default is 30000 ms per HTTP exchange, including retries and stream reads. A wait loop shares one deadline across all its polls. Higher-level workflows can perform multiple exchanges. Guest execution timeouts remain independent.

Both transports allow three attempts total using identical request data, key and revision on interrupted acknowledgements or 429 and 503. Retry-After must contain one or two decimal digits and specify at most five seconds. Otherwise the caller receives the error. A retry cannot start after the deadline. Save a request key and revision before submitting a command so another process can recover it after an ambiguous outcome. CLI start accepts --key and --revision together. MCP start accepts key and revision together. CLI and MCP cancel and stop accept an optional key.

Only a complete SSE data line followed by a blank line advances the cursor. A transport deadline or premature EOF leaves job ownership unchanged. Resume events after the last complete sequence. Poll for status or explicitly cancel the operation and confirm the result. CLI transport timeout exits 124 and writes a DEADLINE error on stderr. MCP returns partial frames even without a progress token. If progress was requested, deduplicate by sequence.

## Reproduction

Use Node 24 with native TypeScript support, Python 3.11 or newer and jsonschema 4.26.0. Run from the repository root. PowerShell commands follow.

~~~powershell
$env:PYTHONPATH = "clients"
python -B -m unittest control.test_wire control.test_admin control.test_service test_clients test_firecracker
node --test clients/sdk.test.ts
python -B -m control.accept
python -B clients/journey.py
~~~

Windows with Node 24.19.0 passed 43 Python tests and 10 Node tests, both HTTP end-to-end examples, six simulator journey cases and three CLI/MCP checks. The Ubuntu distribution build of Node 22 lacked TypeScript support. Selecting the installed Node 24.15.0 runtime fixed the loader failure. Ubuntu WSL then passed the same 43 Python and 10 Node tests, both examples and all journey checks.

The [transport test](../../control/test_wire.py) starts the real HTTP handler, SQLite service and Linux development queue with workers deliberately stopped. It truncates the first committed command acknowledgement. Each of Python, TypeScript, CLI and MCP recovers the same operation and one queued job. The fixture appends a stdout frame to the durable log and holds back completion. The clients disconnect at a 500 ms deadline, the server stops tailing, and the job remains pending. Each client explicitly cancels, polls or verifies the recorded result, and resumes at sequence 2. A separate credential test truncates an issued key response and verifies the redacted conflict.

The full route suite exercises the simulator and workerless queue. Component checks cover all four backend profiles. These tests establish local HTTP behavior. Guest execution, launched-worker death and PostgreSQL recovery have separate acceptance fixtures.
