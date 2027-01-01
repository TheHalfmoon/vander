# R056 Ã‚Â· Recovering a drained VM cell

The supported deletion target is the SHA-256 lookup digest of a revoked
firecracker-dev credential. The controller stores a unique non-authenticating
marker `erased/<id>` in its place. Retaining the ID preserves foreign keys
from jobs, team bindings and VM sessions. Audit, tariff, usage and settlement
records remain available. All restored credentials stay revoked.

## Operator procedure

Use one trusted external ledger for each recovery domain. Keep it outside
all cell directories on private local storage with working SQLite locking.
Serialize maintenance and recovery across that domain. Use the same trusted
bootstrap, signed package and offline host as for normal cell maintenance.
The following example assumes the current directory contains the trusted
distribution scripts and `/private/recovery` already exists.

1. Run `python3 -I deletion.py /private/recovery/ledger.db` once at
   enrollment. Save the printed head independently in an access-controlled,
   rollback-protected operator record. Bind it to the domain and its backup
   inventory. For existing installations, reconcile any prior deletions before
   enabling recovery. Never initialize a new ledger to recover from a missing one.
2. Stop service, terminate workloads, settle jobs and run
   `python3 -I cell.py drain node`. A backup taken now with
   `python3 -I cell.py backup node historical.db` may still contain digests.
   Protect the detached backup and independently save its printed SHA-256.
3. For a credential ID in `$ID` and the current trusted head in `$HEAD`, run
   `python3 -I cell.py erase-credential node "$ID" --ledger /private/recovery/ledger.db --head "$HEAD"`.
   Securely record the returned head and refresh the separate ledger backup
   before acknowledging deletion. Repeating a deletion with the current head
   is idempotent. If an interruption leaves the new head uncertain, suspend
   restore and reconcile ledger history with operator and cell audit records.
4. When provisioning a fresh home, append
   `--restore historical.db "$SHA" --ledger /private/recovery/ledger.db --head "$HEAD"`
   to the signed VM setup command. Use the latest independently recorded
   head even for an old backup. Inspect `restore-vm` in the restored audit
   export and compare its backup digest, head and changed-row count with
   the ledger's `recoveries` table. A recovery entry records preparation of
   the restored database. Verify successful setup before serving it.

## Enforcement and limits

Deletion validates a drained cell under the installer lock. SQLite's
rollback super-journal commits the tombstone, digest change and audit event
together. The authority uses sequential records and a hash chain rooted in
a random seed. A missing ledger, sequence gap or mismatch with the trusted
head blocks restoration. The restore writer lock spans candidate publication.
Replay covers all known tombstones, including those for IDs absent from
the backup. Only matching credential rows change. Replay writes a local
audit event before publication and revalidates the candidate. The existing
historical schema validator also accepts drained pre-guardian VM backups.

This is logical erasure in the supported installer. Backups still require
restricted access and separate expiry or destruction. Older binaries, raw
database copies and replacing both the ledger and its trusted head can
bypass this control. There is no hardware-backed counter, remote witness or
distributed writer fencing. The operator must protect the latest head and
avoid concurrent restores, reactivation of retired homes and direct file
replacement. This procedure does not cover guest recordings or other stores.

## Verification

Run `python3 -B -m unittest distribution.test_deletion distribution.test_release`
on Linux. The tests exercise an older populated schema, subsequent deletions,
preservation of unrelated records, stale or missing authority, transaction
rollback, immutable tombstones and active-credential denial. The full
`distribution/accept_vm.py` drill adds a signed install, post-backup
credential erasure, an unrelated credential and a historical receipt check.
The setup-only variant skips the populated guest journey.

The signed local development drill with two sibling writes and two credential records passed on the Linux filesystem. The rehearsal archive 123df19d898778ecd3fd26ce4bac9e7c206684d02e36d6e671a1a8f5ae55f708 produced 27 samples, 15 micro-USD before restore, four terminated boxes after new work, a signed return to compatible code and clean removal. This was a precommit rehearsal.

The initial development ledger format was never released. Rebuild fixtures with a labeled genesis digest. Historical backups are unaffected. The current anchor must be kept outside the recovery domain. An empty ledger initialized with a later checkpoint value is rejected.
