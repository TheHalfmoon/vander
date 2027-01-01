# R041 · Private command preview

[Preview](../../edge/stream.py) is a synchronous, local consumer of a completed command in a live development cell. The controller receives guest results over the existing cell channel and commits stdout with an exit record. This adapter reads those records directly. It opens no listener and leaves guest networking disabled.

Use one dedicated [Gateway](../../edge/gateway.py) viewer per operation. Only the trusted controller holds the owner token. Treat returned bytes as untrusted text. Pull one frame at a time and leave the context on disconnect.

```python
workload, viewer = gateway.enroll(service.owner, sandbox, credential_id)
with Preview(gateway, workload, viewer, operation_id) as stream:
    for frame in stream:
        if cancelled():
            stream.cancel()
            break
        write_private(frame)
```

## Authorization and cleanup

* Entering the context replaces the viewer with an internal principal and invalidates outstanding grants. A one-use preview grant goes to a fixed Bubblewrap helper over a private stdin pipe. A random challenge binds its proof to the workload, operation and output digest. The helper gets no owner or task token, guest output, host network, caller arguments or inherited environment. It runs with dropped capabilities and a read-only system tree. The controller waits for exit with a three-second timeout and consumes the grant before delivery.
* Each 16-byte pull takes the gateway lock and an immediate control transaction through the release decision. Checks cover task suspension in the VM profile, the enrolled credential and read/run/files scopes, tenant and sandbox revision, expiry and idle limits, VM identity and liveness, active jobs, successful command completion, stdout integrity and the 30-second session deadline. Hosted and locally MFA-enrolled projects are excluded. The edge quota charge and frame audit commit before release.
* Exit, cancellation, denied access, completion and consumer exceptions discard the session. Revoke the workload or credential to prevent further releases. Bytes already released cannot be recalled. Broker exit and removal of references limit retention. Python cannot guarantee physical memory erasure. The control records retain their normal retention policy.
* Inspect the edge audit by workload key for stream-open, stream-frame, stream-complete, stream-cancel, stream-disconnect and stream-denied. The audit stores byte counts and decisions. Charges reflect authorized release, including a frame whose downstream write subsequently fails.

## Verification

Run as an ordinary Ubuntu user with `/usr/bin/bwrap` and unprivileged user namespaces.

```sh
python3 -B -W error -m unittest -v edge.test_stream.Stream edge.test_policy edge.test_gateway
python3 -B -W error -m unittest -v edge.test_stream.CellStream
```

The first suite uses seeded control records, real broker execution and injected failure cases. The second requires a provisioned KVM fixture with `VANDER_CELL_ASSETS` set. It compares reassembled guest stdout to the command event API, revokes a separate viewer credential after one frame, and checks the resulting transfer count. A skipped test supplies no VM evidence.

Scope remains narrow. This is post-command output served by a trusted in-process adapter. Live bidirectional guest streams, remote ingress, arbitrary secret delivery to workloads and independent deployment qualification remain open. To disable, stop opening previews and call `gateway.shutdown()` before closing its database.
