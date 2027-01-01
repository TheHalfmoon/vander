# R028 · Loopback API 1.1.0

Fetch `GET /openapi.json` from the running loopback server. It returns the contract for the selected backend. This supersedes the lab API section in the [earlier handoff](../README.md). The [frozen design](../../docs/vander/api.json) remains a planning input. [The runtime document](../../control/wire.py) derives the supported routes, scopes, schemas and security descriptions from that input. The [handler](../../control/__main__.py) compiles the resulting method and path table at startup.

## Client migration

Use numeric IPv4 loopback and the local bearer credential. Organization, project and task creation, credential issuance, rotation and revocation, and signed task statements require the operator secret. Statement signing must also be configured. A scoped key belongs to one task. A valid scoped key cannot issue keys or obtain preview grants. No MFA, public viewer or remote deployment is implied.

Send JSON objects only on operations that declare a body. Omit the body for cancellation, pause, resume, rotation, and deletion. Supply one Idempotency-Key per mutation and the original quoted If-Match revision where required. Preserve these values and the payload on retries. On 409 KEY_ALREADY_ISSUED, the response contains the key ID only. Revoke it before requesting a replacement. A changed request with a reused key gives 409 CONFLICT. Refetch state before deciding whether to start a new request after 412.

A 202 response carries an Operation. Poll pending work until a terminal status. Cancelling a queued command can immediately return failed with CANCELLED. A replay returns the original response. A fresh cancellation after completion returns 409. The operation event stream requires read, run and files. Each SSE data line holds one JSON Frame as defined by `x-frame-schema`. Reconnect with `after` set to the last sequence received. A 410 indicates expired or deleted output. Do not resubmit a command to recover missing output.

A structurally valid owner preview request with an idempotency key and revision returns 422 PREVIEW_DISABLED. The endpoint never returns a viewer credential. The development VM profile exposes an additional template name, VM usage and meter fields, and fork from an eligible paused parent with run, files and fork scopes.

## Reproduction and limits

Run these commands from the repository root. Schema tests use `jsonschema==4.26.0` as a test dependency. Serving the API still uses the standard library.

```text
python -B -m unittest -v control.test_wire control.test_admin
python -B -m control.accept
```

The Windows run passed five wire tests, three catalog tests and the Python and TypeScript simulator journeys. The [wire suite](../../control/test_wire.py) fetches the served document, checks 25 paths and 28 operations across the simulator and a workerless Linux development queue, validates payloads with JSON Schema Draft 2020-12, and rejects malformed examples. The workerless queue makes the pre-claim cancellation deterministic. It executes no guest. The other profiles have component schema checks. This suite does not demonstrate live VM performance, launched-worker fencing, deployment security, or full OpenAPI lint compliance.
