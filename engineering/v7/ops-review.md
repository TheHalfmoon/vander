# Independent functional review of R052 through R055

Reviewed the working tree at HEAD 264d953e632f18b7be019e611c4e9ca5c5494e77, including builds/volume.py and policy.py, runtime/placement.py and deploy.py with Coordinator and Pool, byoc/operator.py and provider.py, their focused tests and the four corresponding engineering/v7 guides.

## Retest evidence

- Windows Python 3.14.7 ran python -B -m unittest -v builds.test_volume builds.test_policy runtime.test_placement runtime.test_deploy byoc.test_provider byoc.test_operator enterprise.test_provider. Of 26 tests, 24 passed and two required pinned Linux. Duration 8.596 seconds.
- Unprivileged WSL Ubuntu ran VANDER_VOLUME_TEST=1 VANDER_CATALOG_TEST=1 python3 -B -m unittest -v builds.test_volume builds.test_policy builds.test_catalog. All ten passed in 7.775 seconds, including both Linux exercises. This corroborates vol2.log.
- A separate Windows transaction probe stubbed image and guest execution, terminated a child at the upgrade probe with exit 42, and read the database from the surviving controller. Writer was NULL, epoch and total were zero, and only v1 remained. Retrying committed v2 at epoch one with no writer and unchanged total.

## Findings and decisions

**R052 major resolved.** A separately committed writer could strand the volume after controller loss. FixtureVolumes.change now claims the writer, checks state, runs against a private copy, publishes and clears the writer in one immediate transaction. The Linux lifecycle test exercised abrupt exit, retry and rollback with the real fixture. The resource test observed the file cap and namespace limits. Accept the local fixture. A crash can leave temporary files and the write transaction serializes other volumes.

**R053 accept local scheduling.** Three signed inventory processes and six concurrent controller threads exercised fairness, quotas, ten non-spare allocations, heartbeat loss, explicit fencing and replacement. Retirement and requeue share one transaction. Using legacy direct placement would bypass fairness. Keep the documented single admission path. Physical host independence and actual guest dispatch remain unqualified.

**R054 accept offline control state.** Tests covered the full upgrade and revert, interrupted rollback, stale heartbeats, refusal with live reservations, and child exit 47 before the audit insert. Reopen showed no partial drain and retry succeeded. Fixed membership requires separate requalification after permanent boot loss. Host installation and physical fencing remain unverified.

**R055 accept offline rehearsal only.** Thirteen BYOC and enterprise tests passed, including synthetic EC2 and Nova plans, current and revoked grants, rollback authorization, altered bytes, SQL failure and child exit 71. Recovery kept sequence one before retry of sequence two. A restored database can rewind authority and version history. Keep the documented enterprise hold pending independent checkpoints, provider and installation validation.

No remaining blocking functional findings within these fixture boundaries. No production release approval, external provider access, paid provisioning or power-loss testing.
