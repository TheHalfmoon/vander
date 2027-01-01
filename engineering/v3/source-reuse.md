# W01 source replay and reuse decisions

On 1 January 2027 the live [replay](../../research/replay.py) matched [157 files and 29 commits](../../research/observations.json). It read every immutable blob link in the [register](../../docs/vander/sources.md), including test and notice paths, and matched all 48 cited anchors case-insensitively on the exact lines. The additional files cover generated clients, older Embed pins and imported dependencies. The [original analysis](../../docs/vander/rea.md) contains the full path traces, deployment assumptions and licensing restrictions.

Run from the repository root. The first check needs only local files. The second also checks public GitHub and PyPI bytes in memory, without running downloaded code. The third runs Vander's origin rejection fixtures.

```sh
python -B research/replay.py
python -B research/replay.py --live
python -B supply/origin_test.py
```

All three passed, including two origin tests. These are static research findings against the [original checks](../../docs/vander/requirements.json). Upstream tests were inspected as references only. Successful replay requires the recorded pins, independently of current branch heads. Public API rate limits or unavailable blobs cause live verification to fail.

|ID|Original verification|Verified evidence and disposition|
|---|---|---|
|R011|Compare tag merge base and rename history|Daytona v0.190.0 resolves to 01c502bb, also the merge base with Nightona 3a0af2b3. Ahead 29, behind zero. The recorded ten changes occur in order, including 20a1149c rename, ba14adca copyright restoration and 76812d09 client regeneration. v0.191.0 and September activity give no continuing maintenance guarantee. Reject a wholesale rename.|
|R012|Follow mutation to guarded API and proxy tests|UI client.create and Cobra CreateSandbox converge on the generated API. Global canActivate and organization resolution precede snapshot selection. Proxy Authenticate has separate auth context fixtures. Keep scoped authorization and private preview grants in Vander.|
|R013|Resolve wrappers, generated clients and tests|All four wrapper calls and associated test paths resolved. Added direct checks of create_sandbox in Python and Ruby and createSandbox in Java and TypeScript under libs/api-client*. Keep Vander's own clients. No compatibility claim for foreign wire models.|
|R014|Verify refusal, compose images and upstream names|Runner job execution returns “pause is not supported for sandbox type”. Persisting an image cannot demonstrate process resume. Compose still uses daytonaio API, proxy, runner and SSH images. The billing URL, terminal bucket and upstream SDK references exclude blind substitution. Reject the second queue and hosted defaults.|
|R015|Resolve runtime and nested licenses and deployment limits|E2B Apache root and MIT SDK subtrees require separate notices. Compose uses privileged services. Embed's single-machine KVM, TUN, cgroup v2 and host-local RPC assumptions exclude an unreviewed multi-host deployment. Reject the custom VMM pending provenance.|
|R016|Trace duplicate create through gRPC admission|Python and JS create paths map to PostV2Sandboxes. Fingerprint replay tests precede placement.PlaceSandbox, client.Sandbox.Create and ReserveWithin in the trace. Keep replay and admission under one local authority. No external scheduler.|
|R017|Inspect launch, control boundary and guest start|Namespace command, Firecracker socket, CreateNetwork, usage_usec and envd proc.Start expose distinct host and guest boundaries. Use independent host metering and fenced control in the lab. Do not accept a guest counter as a charge.|
|R018|Check refusal tests, storage modes and pinned gaps|Checked pause refusal, unresponsive guest and checkpoint write-boundary test paths. Template ReadAt and builder CreateSandbox are separate from restored RAM. At c775685f Compose pins cce5db33, whose resume uses startSandbox instead of startSandboxInternal and whose reporting script URL returned 404. Keep local storage and require explicit recovery before cross-host claims.|
|R019|Verify canonical paths and VMM trade-offs|Firecracker restore and jailer are the stock candidate. Kata requires CRI integration, canonical gvisor/gvisor uses a syscall boundary, Cloud Hypervisor adds a second device and migration stack. Defer all three.|
|R020|Inspect OCI and policy boundaries|containerd checkpoint validation belongs to task lifecycle, BuildKit gateway to untrusted image build and Cilium selectors to network policy. Defer these dependencies until separate builder isolation and datapath rights are established.|
|R021|Verify event, billing, browser and viewer boundaries|OpenMeter ingestion is downstream of holds. Lago introduces another billing authority and AGPL review. Exclude both. Playwright BrowserContext is used through the Python API in interactive/live.py. Defer noVNC RFB distribution until viewer consent and file-level notices are resolved.|

## Additional live reuse

The [development fixture](wsl.md) wraps the actual stock Firecracker 1.19.0 release binary. Jailer was staged and version-checked only. Ubuntu Linux boots an original static init and optionally uses three matching virtio-vsock modules inside the guest. No vendor executable was renamed, added to Git or included in the installer. Kernel and module package pins, exact source digest checks and VMM API contract must be refreshed together before repeating a changed cohort. The 12 optional internal references were not imported. No percentage of upstream source reuse can be inferred from link or test counts.

## Actual imports and reversal

* [Firecracker](../../supply/firecracker/README.md) v1.19.0 uses release commit 2877ca69, distinct from the register's research head. The 82,080-byte source Swagger digest matches the locked release member and contract source field. The replay checks local LICENSE and NOTICE digests. API definitions and reduced route metadata are redistributed with attribution. The VMM and jailer remain external. Revert the adapter and contract together and keep launch disabled on mismatch.
* [Psycopg pool](../../control/pool.py) uses ConnectionPool with bounded waiters and transaction-scoped admission. The [3.3.4 wheel](https://pypi.org/project/psycopg-pool/3.3.4/) SHA-256 is pinned in the replay. Its pool.py matches the [pool-3.3.4 source](https://github.com/psycopg/psycopg/blob/c45ab2a76fcc58387f557c5e1903371439aef448/psycopg_pool/psycopg_pool/pool.py) byte for byte. This compares the core module only. Preserve LGPL terms when distributing the dependency. Revert to the existing non-pooled transaction path after draining connections.
* Playwright integration requires a separately installed package and browser. Disable the optional interactive path if unavailable. Source inspection of the TypeScript project cannot establish the installed Python package or browser build identity.

**Launch remains on hold.** Source and wheel comparisons share upstream trust domains. A complete deployment SBOM, independently verified artifact provenance, runtime listener and telemetry checks, enforced stop coverage across every dispatch path and independent sign-off remain outside this static replay. No Nightona or E2B orchestration code is imported by this audit.
