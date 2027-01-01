# R038 local checkpoint custody

The development controller keeps snapshot IDs and bindings in its own SQLite
database. A separate private Linux directory holds the encrypted .sleep files
and vault.sqlite. Exclude this entire directory from controller backups. The
vault is the authority for each key, even after restoring older controller data.
Use a dedicated local filesystem with working SQLite locks, durable fsync and
owner-only access. No VM or untrusted user may access this directory.

The trusted controller authenticates callers, fences active work and supplies the
current integer Unix time. It generates a fresh random 32-byte key per save,
publishes ciphertext, then registers its byte count and compact JSON binding
[task, box, revision, sequence, expires]. Authorize and destroy require an exact
ID and binding match. The codec authenticates the binding and runtime profile.
Vault access by itself grants administrative power. The binding is public
metadata and does not authenticate a customer.

## Disposal and recovery

Authorization denies access at expiry. An observed expiry permanently clears
the key, including if the host clock subsequently moves backwards. Sweep revokes
expired keys and retries incomplete disposals. Run sweep again after downtime or
an I/O failure. A controller crash after file publication but before registration
can leave unregistered ciphertext. Keep the original file list for reconciliation
and investigate such files offline before removing them.

SQLite uses rollback journaling, EXTRA synchronization and secure deletion.
The first commit clears the key and records the original reason and revocation
time. Portable removal unlinks the ciphertext and syncs its directory. The
second commit records completion. A retry preserves the original receipt and
removes any reintroduced ciphertext. Tombstones retain the ID and a SHA-256
fingerprint to reject reuse. Keep these records for the lifetime of the vault.

## Independent check

Run `python3 -B -m unittest -v control.test_vault` on Linux. The restore test
uses the real encrypted codec with synthetic state, restores an old metadata
database and ciphertext, then checks that access remains denied. Other tests
inject unlink and directory sync failures and exercise expiry at the boundary.

An auditor with trusted local access can inspect a known existing registry
using SQLite in read-only mode. Bind the requested snapshot ID to ?.

```sql
SELECT sid, binding, expires, size, reason, revoked_at, removed_at,
       secret IS NULL AS revoked
FROM snapshots WHERE sid = ?;
```

Compare every receipt field, require revoked = 1 and a non-null removed_at,
and check that the corresponding .sleep path is absent. Vault.verify performs
these checks on a receipt dictionary. A missing row or pending unlink cannot
prove disposal. The receipt is local evidence, without a remote signature.

This boundary assumes the host, clock and live vault are trusted. It cannot
protect against restoring an older vault, copied keys, disk snapshots, process
memory capture or a malicious administrator. SQLite secure deletion does not
guarantee physical media erasure. Production managed key custody and independent
anti-rollback storage remain external requirements.
