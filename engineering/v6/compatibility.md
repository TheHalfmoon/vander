# W19 · Pinned Python client compatibility

The [SDK check](../../migration/sdk_check.py) exercises two published generated Python clients against synthetic in-memory transports. It then validates the [sanitized requests](../../migration/sdk-wire.json) and replays only a private create and explicit delete through the real Vander Python client against a fresh loopback simulator. The [four recipe profiles](../../migration/README.md) remain separate planning aids.

| Published package | Exercised calls | Explicit denial |
|---|---|---|
| [E2B 2.68.1](https://pypi.org/project/e2b/2.68.1/) | Generated `post_v2_sandboxes.sync_detailed` and `delete_sandboxes_sandbox_id.sync_detailed` with HTTPX MockTransport | Memory-preserving pause cannot be promised by this simulator |
| [Daytona API client 0.190.0](https://pypi.org/project/daytona-api-client/0.190.0/) | Generated `SandboxApi.create_sandbox` and `delete_sandbox` with the urllib3 pool request intercepted | Stop has no supported translation into delete |

The bridge accepts only the captured field sets and synthetic identifier. E2B explicitly disables internet access and automatic pause. Its sandbox TTL is 600 seconds. Daytona explicitly sets private visibility and blocks all network access. Vander receives a separately selected 600-second lifetime because the provider request has no equivalent sandbox TTL. Both tests select the local python-v1 label and a synthetic 500 micro-USD ceiling. The check transfers no provider snapshot, file contents, environment variables, provider identity or payment information.

## Reproduce

The live client run used Ubuntu 26.04 LTS on x86-64, Python 3.14.4, Bubblewrap, dpkg-deb and prlimit. Run from the repository root. Use a separate empty directory for the artifact cache. The first command fetches public artifacts only. Omit it when the verified cache is already available.

```sh
python3 -B -m migration.sdk_check ../sdk6 --fetch
python3 -B -m migration.sdk_check ../sdk6
python3 -B -m unittest -v migration.test_sdk migration.test_adapter
```

The [lock](../../migration/sdk-lock.json) contains two PyPI wheel SHA-256 digests and 16 Ubuntu archive SHA-512 digests from APT package metadata. The selected SDK sources were inspected for imports, request construction, response handling and transport hooks. The generated E2B client is imported directly from its wheel subdirectory to avoid loading unrelated orchestration dependencies. No setup, post-install or package-manager installation script runs. The lock applies to this test environment. It does not establish a comprehensive audit of the dependencies or publisher identity.

The [capture child](../../migration/sdk_capture.py) runs under a new network, PID and mount environment with a clean environment, a private temporary filesystem, read-only package copies and isolated Python startup. Debian packages are extracted as files only. External socket use is also blocked by a Python audit hook. No user credentials, provider endpoints or host project tree are supplied. Both transports assert the synthetic origin and authorization value. The child returns request method, path and body only. The parent checks the complete trace before creating a local service. Third-party code runs in the child only.

## Observed result and limits

The WSL run recaptured both clients and matched the saved requests. Each client parsed a synthetic 401 using its own response model or exception. Each accepted pair produced one terminated Vander sandbox, a final receipt, no remaining hold and zero debit. A revoked key returned HTTP 401 AUTH on the local service. The two unsupported actions were checked separately and rejected. Nine Windows tests passed, including corrupted package rejection, changed-wire rejection, malformed options, extra operations and mismatched target IDs. The unit suite alone replays saved requests. Run the second command above to require actual upstream SDK execution.

This covers generated HTTP clients and the specified lifecycle subset. High-level orchestration, provider command execution, file transport, memory snapshots, retries across providers, production credentials, real provider responses and general drop-in compatibility remain unverified. No provider service was called. No external SDK package is bundled in the repository.
