# R055 · Offline host installation and trust recovery

The [rehearsal](../../byoc/rehearsal.py) installs an approved development bundle on a disposable Linux host. Its only provider transport is an HTTP collector fixture bound to 127.0.0.1. The client reads one EC2 reservation or Nova server using GET /v1/{ec2|nova}/{account}/{cell}. It requires a 200 JSON response with one explicit length up to 65,536 bytes. Redirects, compression and transfer encoding are refused. Each response carries the provider export, observed egress, CPU, memory, disk, observation time and a hex signature. The existing [adapters](../../byoc/provider.py) normalize these facts and verify the inventory signature against the delegated key before installation. Only trusted checkout bundles may run.

## Reproduction

Use an ordinary Linux user, a clean checkout with original file bytes, Python 3.11+ with SQLite serialization support, cryptography with Ed25519 raw public keys and the Linux development worker prerequisites.

    python3 -B -m unittest -v byoc.test_rehearsal byoc.test_provider byoc.test_operator enterprise.test_provider

All 17 tests passed without skips on Ubuntu WSL in 2.875 seconds. The four [new tests](../../byoc/test_rehearsal.py) include bootstrap, upgrade, higher-sequence rollback and recovery. Each of these four successful installations used distribution.manage.install and the installed distribution.cell.preflight under isolated Python. The fixture configured two workers and four slots, ran the Linux pwd probe, issued a temporary task key and exercised sandbox creation and deletion. Temporary directories are removed after each probe. No daemon remains running.

The tests also refuse changed signed inventory, exposed egress, redirects, an unavailable customer key, expiry during installation, stale releases and a revoked package. They interrupt the installer and interrupt publication after the external checkpoint changes. Restoring an older host database preserves the current version history and a deletion tombstone. Replacing the external checkpoint with an older copy fails against the expected digest. Removing it blocks recovery.

## Recovery procedure

1. Follow the [offline handoff](../v7/provider.md) for verified operator claims, clock, two pinned roots, two delegates, a separate inventory signer and cumulative withdrawals. Use two separate private directories owned by the operator with mode 0700. Dedicate one to the host database and one to the external witness. Keep the host database offline throughout each operation.
2. Create a Rehearsal with these file paths and trust inputs. Use delegate with a null head only for a new enrollment. Preserve the returned SHA-256 head separately in trusted custody after every successful mutation. A missing checkpoint is a recovery incident. Never enroll over a lost deployment.
3. Use fetch with the local collector port, provider and policy. Supply the resulting snapshot with the dual-approved release, package and signatures to deploy. The return value contains the new head and deployment plan. For rollback supply the latest sequence that used those exact bytes as rollback_from and sign a higher release sequence. Use erase and restore through the same wrapper for synthetic records.
4. To recover, supply the independently retained current head, operator identity and fresh signed snapshot to recover. The witness contains the full operator state including packages, records, authority, approvals, withdrawals and tombstones. The wrapper verifies the digest and trust domain, checks the active release and current inventory, repeats the disposable installation and reconstructs the local database. The host database alone cannot authorize an operation.
5. Publication takes an exclusive local file lock, writes and syncs a temporary checkpoint, replaces the witness and syncs its directory before updating the host database. If acknowledgment is lost, stop and reconcile the latest digest with the trusted custodian before retry. Never trust a replacement digest supplied by the recovering host alone.

**Partial engineering evidence.** The fixture uses local plaintext storage with synthetic records. Preserving both the witness and its current head is essential. Rewinding both together is outside this protection. The tests provide no independent trusted storage, trusted time, power-loss qualification, real cloud API or IAM validation, persistent host rollout, or paid infrastructure. Keep those deployment gates open.
