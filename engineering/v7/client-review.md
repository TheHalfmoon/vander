# Independent functional review of R069 and R071

Decision: accept the scoped admission controls and compatibility experiment. No blocking functional findings. This review does not qualify hardware, certify SDK parity or authorize deployment.

## R069

Severity: informational. Only a single fixed profile can be represented. runtime/capabilities.py checks exact field sets, types, values and the digest. Both Scheduler.submit and Coordinator.place call admit before existing-job lookup. Both placement paths recompute host capacity and freshness for new reservations. Coordinator.register still requires the signed qualification checks. The tests cover denial without queue or allocation writes, mismatched images, replay and insufficient spare capacity.

Impact: image approval remains the independent verifier's responsibility. A second profile needs durable profile identity through queueing and recovery. Legacy heartbeat expiry is an upgrade prerequisite as documented in engineering/v7/capabilities.md. No new guest or GPU support is established.

## R071

Severity: informational. migration/sdk_check.py verifies pinned archives and starts an isolated child. sdk_capture.py intercepts generated client calls. sdk_live.py compares each request with the expected operation and returns observed Vander IDs or the revocation error in provider-shaped responses. The test checks terminated inventory, released holds and the task receipt. The compatibility matrix correctly distinguishes native file, command and event operations, queued cancellation, explicit retry and the E2B-only lifecycle extensions.

Impact: the bridge is a controlled simulation over real loopback HTTP. It does not establish high-level SDK compatibility, automatic retries, in-flight cancellation, live guest execution or Daytona pause, resume and fork. Keep these open.

## Independent retest from repository root

- Windows python -B -m unittest runtime.test_capabilities runtime.test_coordinator runtime.test_placement migration.test_sdk migration.test_sdk_live migration.test_adapter passed all 25 tests.
- WSL Ubuntu python3 -B -m migration.sdk_live ../sdk7 passed the synchronous bridge for e2b-python@2.68.1 and daytona-api@v0.190.0, native data plane and queued cancellation.
- WSL Ubuntu python3 -B -m migration.sdk_check ../sdk7 passed both synthetic fixture and replay checks separately.

Used the existing offline cache. No provider connection or package installation.
