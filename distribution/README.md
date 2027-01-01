# Offline lab distribution

Scope is the local SQLite simulator for synthetic data only. No entitlement to host customer workloads, no VM installation and no remote deployment. The source package needs Python 3.11+ with SQLite. Node and browser tooling are separate test prerequisites. PostgreSQL deployment and recovery, signed release infrastructure, enterprise identity, production HA, offline revocation feeds and BYOC provisioning remain unqualified.

## Build and install

From an audited clean Git checkout run these commands with a new, trusted, access-controlled parent directory outside the checkout. Examples assume a private sibling folder called vault on a filesystem supporting hard links. Use a non-admin account, restrictive filesystem ACLs and encrypted storage. Never commit the package, database or environment.

```sh
git status --porcelain
git rev-parse HEAD
python -B distribution/test_release.py
python -B distribution/manage.py bundle ../vault/vander.zip
python -B distribution/manage.py install ../vault/vander.zip ../vault/release-A DIGEST
```

Replace DIGEST with the independently trusted SHA-256 printed at bundle time. Record it with the reviewed SHA in a separate controlled channel. A checksum detects corruption, it does not authenticate the issuer. For offline transfer take the zip and a separately authenticated copy of manage.py. Do not execute files from an unverified zip. The bundler selects exact paths from the Git index and reads blobs directly. Untracked files and working-tree edits are excluded. Review staged changes before building. Archive order, modes, timestamps and uncompressed content are deterministic. This is an allowlisted runtime subset, not a project mirror. Installation requires a new directory. Never run a partially extracted release.

From release-A set VANDER_OWNER through a local secret manager to a fresh random token of at least 32 ASCII characters. Then run `python -B -m control --db ../lab.sqlite --port 8787` and open http://127.0.0.1:8787/ on that machine. Keep ingress local and disable external forwarding. Verify authentication, create, pause, resume, termination and receipt against disposable data.

## Consistent recovery and rollback

Terminate all sandboxes and stop all writers. From the installed release run

```sh
python -B distribution/manage.py backup ../lab.sqlite ../before.sqlite
python -B distribution/manage.py restore ../before.sqlite ../recovered.sqlite BACKUP_DIGEST
```

Use the backup command's separately retained digest. The backup uses SQLite's consistent snapshot API. Restore validates a private copy, checks schema, integrity, foreign keys, drain state, budget bounds and sandbox gross journal totals. Restored scoped credentials are revoked. Use a new owner token. Publishing a database uses a no-overwrite hard link. Missing disk space, conflicting destination, unsupported hard links or mismatched schema require investigation, never in-place overwrite.

For upgrade install release-B side by side. Exercise release-B on a separate restored database while keeping release-A and its database unchanged. Validate with isolated probes, then switch manually while stopped. For rollback before admitting new writes, restart release-A on the original database. If any new activity occurred, freeze both, preserve the records and reconcile every intervening debit, deletion and revocation before choosing a database. No automatic cross-version migrations or post-cutover replay. The test proves switching between two compatible packages, not recovery from arbitrary schema changes.

Restoration is a quarantine step. Keep dispatch disabled, review pending outbox rows, reconcile totals against independent records and replay deletion requests before using restored data. Database checks alone cannot establish freshness. Backup files can contain sensitive identifiers, digests, audit entries and operation history. No built-in encryption, automatic expiration or physical erasure. Inventory all copies, retain only through the approved rollback window and retire them under your storage and key-disposal policy.
