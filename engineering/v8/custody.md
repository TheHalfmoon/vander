# R038 Â· Split snapshot custody

A dedicated development cell can place wrapped checkpoint keys and the revocation witness in separate private directories outside the controller database and the encrypted image tree. Each snapshot uses a fresh AES-256-GCM wrapping key in the witness. The key registry holds only the wrapped 32-byte checkpoint key, a random nonce, identity and fingerprint. Associated data binds the enrollment, snapshot and canonical task, box, revision, sequence and expiry. The existing encrypted image format and guest compatibility checks remain unchanged.

## Enrollment

Use three disjoint canonical absolute paths on trusted local Linux storage. Each directory must be owned by the service account and accessible to that account alone. Prepare fresh key and witness directories. From the reviewed checkout run

    python3 -B -m control.custody ABSOLUTE_KEYS ABSOLUTE_WITNESS

Retain the returned enrollment identity with the cell configuration. Never reuse a pair for another cell. Enrollment refuses existing registry files. If an interrupted enrollment leaves a partial pair, quarantine it and use fresh empty directories. Opening Custodian(directory, keys, witness, identity, trusted_head) always requires existing registries. A missing witness, mismatched enrollment, missing live envelope or conflicting revocation fails closed.

## Disposal and recovery

The controller uses the Vault lifecycle API. SQLite ATTACH with on-disk rollback journals and synchronous EXTRA commits removal of a wrapping key and its envelope, identity-bound revocation history and disposal reason together before unlink. A failed unlink or interrupted directory sync leaves a replayable operation. Completion records a receipt checked against the witness and file absence. On startup reconcile removes returned ciphertext and reapplies revocations even if an older wrapped-key database is restored. Unrelated available envelopes remain usable. A missing live envelope requires a matching backup. No fallback can reconstruct its key.

Before backup or recovery quiesce all controllers and finish pending removals. Keep the witness authoritative outside the restored data. Use consistent SQLite backups, preserve mode 0600 and never copy live rollback journals independently. Do not include the witness in the controller or key backup. A backup of wrapping keys made before deletion can defeat key erasure if restored with the earlier envelopes.

For a separate rollback check retain the current custodian.checkpoint() after each revocation in independently protected storage. Supply that exact authenticated value as trusted_head on recovery. Each transaction recomputes the enrolled revocation chain and requires that prefix. Subsequent new revocations extend it. A retained value cannot protect deletions more recent than itself. If both registries can roll back together and the independent head is lost, do not restart service. No automatic head publisher, remote key service, physical media erasure or independent administrator is provided by this local fixture. A malicious operator controlling both databases and the process is outside the guarantee.

## Checks

    python3 -B -m unittest -v control.test_custody control.test_vault

Fourteen Ubuntu WSL2 tests passed with zero skips. They include concurrent deletion, process exit between key erasure and unlink, replay after failure, expiry followed by clock regression, older key backups, stale witness, two-store rollback with an independently retained prefix, modified ciphertext, wrong enrollment, missing authority and transaction rollback. The five existing Vault cases exercise the original profile independently. Use SQLite on storage supporting its multi-file atomic commit requirements. These local interruption checks do not establish power-loss durability, an external KMS, or production qualification.

## Service integration

Start a fresh private cell with VANDER_OWNER and VANDER_DB already provisioned and the ordinary Firecracker flags. Append --persistent-sleep --vm-idle 15 --custody ABSOLUTE_KEYS ABSOLUTE_WITNESS IDENTITY. The database profile binds the enrollment and the witness pins the canonical image directory. A different controller path cannot reconcile another cell. A missing option cannot fall back to the original vault. Explicit pauses need explicit resume. Idle sleep can wake on work.

To record the current deletion head under independent custody, use python3 -B -m control.custody ABSOLUTE_KEYS ABSOLUTE_WITNESS --checkpoint ABSOLUTE_IMAGES IDENTITY. ABSOLUTE_IMAGES is the canonical database path suffixed with .sleep. Keep the latest head outside the backed-up stores. Supply it via VANDER_CUSTODY_HEAD before restart. Losing the latest external head and simultaneously restoring both registries leaves an unresolved rollback risk. This mechanism checks a trusted prefix. It cannot establish freshness of a head supplied by the operator.

The live test in control.test_sleep.Sleep.test_split_restart verified restart, manual resume, retained guest output, final hold release and refusal of a simultaneous rollback across controller, ciphertext and registries. Fourteen local custody and vault cases passed separately in the same run.
