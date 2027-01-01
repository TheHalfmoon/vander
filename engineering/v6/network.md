# W08 · Private simulator preview

[The exchange](../../edge/gateway.py) is a separate, short-lived local fixture. The main API continues to return PREVIEW_DISABLED. The gateway never provisions a guest, changes host firewall rules, selects remote destinations, or opens guest ports. It can observe the lifecycle of an independently booted development VM. The peer serves generated text only. Neither caller nor sandbox supplies a target address.

## Run the fixture

From the repository root run the following with Python 3.11 or newer. No third-party library is required.

```text
python -B -m edge.gateway
python -B -m unittest -v edge.test_gateway edge.test_policy
```

The Windows smoke exchange returned 201 for issuance, 200 for the first read, and 404 on replay. All 18 tests passed. The command creates temporary control and policy databases, starts two IPv4 loopback listeners on operating-system-selected ports, checks the exchange and closes both. It prints no credentials.

## Trust and limits

1. A trusted local operator calls `Gateway.enroll` in process with the local control owner secret, sandbox ID and credential ID. The gateway accepts only a ready, unexpired, non-idle sandbox and a current matching credential with read and files scopes. It resolves the organization, project, task and revision from SQLite. Registration records a simulator or development VM observer event. It does not certify host evidence.
2. The operator gives the intended client a separate random viewer secret and workload path through a trusted channel. This fixture holds both in process. A control key cannot act as the viewer. The path is a workload hash without credentials. Host and Origin must identify the viewer listener exactly. Cookies, bodies, upgrades, alternate paths and query parameters are refused.
3. POST to that path with the viewer bearer returns a one-use 30-second grant as plain text. GET requires the same viewer bearer and the grant in `X-Preview-Grant`. Grants are held as digests, limited to 60 per workload per rolling minute, and bound to a specific viewer, workload, revision and action. A workload registration lives at most one hour. Do not put either credential in a URL.
4. The gateway opens a connection only to its own synthetic listener. The peer requires a per-request proof and signs its response with a process-local shared secret. The gateway creates fresh upstream headers, refuses redirects and transfer encodings, and buffers at most 64 KiB of response content. Responses use sandbox CSP, private no-store, nosniff and plain text. The policy rechecks credential and workload status after buffering and before authorization of delivery.
5. The [policy store](../../edge/policy.py) reserves authorized response bytes and records the delivery decision in one SQLite transaction. A 100 MiB limit applies across synthetic package and preview bytes per task, including after pause and resume. It counts authorized payload bytes, excluding headers and transport overhead. A dropped connection after authorization can consume quota. This counter has no monetary settlement.
6. Revoke the task credential in the service or call `Gateway.revoke(workload)` in process. Revocation before the final authorization check withholds buffered data. Once released, bytes cannot be recalled. Restart discards viewer sessions and capabilities. A new sandbox revision is required for admission against the same durable epoch record.

## Evidence boundary

The [HTTP tests](../../edge/test_gateway.py) check cross-organization denial, same-credential viewer isolation, expired grants, host and origin rejection, direct peer denial, oversized data, task quota across restoration, audit failure, peer secret mismatch and captured canaries. One test blocks the synthetic peer, revokes the service credential while connected and confirms the viewer receives an empty 404 with no quota debit.

This single-user loopback fixture provides no TLS, external identity provider, browser delivery channel, public ingress, production secret custody, continuous streaming revocation, independent host attestation or guest network enforcement. The [offline controls](../../edge/preboot.md) still govern real-workload admission.

## Live development VM result

[The MicroVM test](../../edge/test_vm_gateway.py) requires an authorized ordinary Linux user, delegated systemd scopes, KVM and provisioned development assets. Set `VANDER_CELL_ASSETS` to the verified local asset directory before running `python3 -B -m unittest -v edge.test_vm_gateway`. An unset variable skips the fixture. Require one executed passing test for evidence.

The WSL Ubuntu run executed one test in 5.431 seconds. A dedicated control HTTP server booted a summary-v1 MicroVM. The gateway observed the current credential, VM owner, boot identity, scope, execution epoch, latest measured process count and absence of active jobs. It accepted one synthetic peer response and denied replay. An operator revoked the separate viewer key via HTTP during the next upstream read. The viewer got an empty 404, failed subsequent key authentication with 401 and could not issue another grant. The task operator still observed READY. Only the first response counted toward the byte cap. Explicit stop produced a verified signed statement with a final stop record, zero remaining measured processes and no remaining budget hold.

The synthetic peer never entered the VM. This run demonstrates lifecycle and credential binding to a real development VM. It leaves guest port forwarding and external networking unqualified.
