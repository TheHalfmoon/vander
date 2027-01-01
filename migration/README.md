# W19 · Review a migration offline

Use Python 3.11+ at the repository root. No provider package, network access or key is needed for planning and tests.

```python
import json
from pathlib import Path
from migration.adapter import plan

recipes = json.loads(Path("migration/golden.json").read_text())
profile = "daytona-api@v0.190.0"
steps = plan(profile, recipes[profile], task="demo-task", budget_u=50000)
print(json.dumps(steps, indent=2))
```

The example caps one new sandbox at $0.05, gives it 600 seconds to live, runs `echo ok` with a five-second timeout and terminates it. Planning only returns the proposed calls. Keep the output private if your files contain sensitive content.

## Recipe format

These are hand-authored migration recipes. Rewrite the source calls as operations in [golden.json](golden.json). The keys below identify exact [source baselines](../docs/vander/sources.md). No wildcard versions or raw SDK payloads are accepted.

| Profile | Required create fields | Exec timeout | Required final operation |
|---|---|---|---|
| e2b-python@2.68.1 | template, timeout in seconds | timeout in seconds | kill |
| e2b-js@2.68.0 | template, timeoutMs | timeoutMs | kill |
| daytona-api@v0.190.0 | snapshot, ttl_s | timeout_s | delete |
| nightona@3a0af2b34cf789ce5cb9385ef1d8b17cc65c977c | snapshot, ttl_s | timeout_s | delete |

- Choose `python-v1` explicitly. No snapshot content transfers. Set a new lifetime of 30–3600 seconds. A provider request deadline cannot infer a sandbox lifetime.
- Supply a Vander task and integer ceiling of 140–1,000,000 micro-USD. The service still applies the task limit.
- Use `{"op":"write","path":"hello.py","text":"print('ok')"}` and `{"op":"read","path":"hello.py"}` for single relative filenames. UTF-8 writes are limited to 65,536 bytes.
- Use explicit argv for exec. The lab subset accepts pwd, echo with simple arguments, cat with one filename and python hello.py. No shell expansion. Require 1–300 whole seconds, including after millisecond conversion.
- E2B connect inspects the current sandbox. A paused sandbox remains paused until a separate resume. Resume can consume budget. Daytona stop and archive have no mappings.
- Include 2–100 steps. Missing cleanup, public links, credentials, network options, background work or any unsupported step raises `UnsupportedFeature` before dispatch.

## Rehearsal and recovery

Run `python -B -m unittest migration.test_adapter -v`. Five tests exercise the real Vander Python client through an in-memory transport. The four inputs share expected create, revision check, command and delete requests. Tests also inject denial, exit 7, timeout and cancellation and require cleanup. Fixtures are synthetic. For the separate pinned Python client capture, narrow supported subset and limitations, see the [W19 verification guide](../engineering/v6/compatibility.md). Production eligibility remains open.

For an approved disposable local lab, call `replay(client, profile, recipes[profile], task="demo-task", budget_u=50000, key=unique_id)` with a scoped [Vander client](../clients/README.md). This creates a sandbox. The key applies only to creation. Never automatically retry an entire recipe. On ambiguous failure reconcile the operation and receipt before any new attempt. Output contains native intermediate Vander results. A nonzero exit, timeout or cancelled stream ends execution early. API errors propagate. The client attempts termination on context exit. Verify final usage and released holds even when cleanup raises.

On source drift, remove the affected profile from use, preserve the original workflow, and retest against an approved pinned client and sanitized recordings before advertising compatibility. Keep rejection counts by profile without storing recipe contents.

For the isolated SDK bridge to a running local service, see the [W19 lifecycle matrix](../engineering/v7/compatibility.md).
