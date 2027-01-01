# Vander Self-Hosted · offline control plane

Use one unprivileged operator on one host with a private parent directory on encrypted local storage supporting file locks, atomic rename and hard links. Set restrictive Windows ACLs or Linux mode 0700 before setup. Use the Linux filesystem inside WSL. Keep the directory outside the checkout and inaccessible to other users. Python 3.11+ with SQLite and cryptography 40+ in the isolated interpreter are prerequisites. Prestage these dependencies through the customer's approved offline software channel. This procedure starts a loopback development control plane. It does not qualify a VM host or permit hostile workloads.

## Signed installation

From a clean reviewed checkout run `python -B distribution/test_cell.py` and `python -B distribution/test_release.py`. Build as below with `python -B distribution/manage.py bundle ../vault/vander.zip`. Authenticate the three bootstrap files `cell.py`, `manage.py` and `upgrade.py` independently before placing them in the vault. Run these examples from the vault. On the offline signing station only, use a protected raw 32-byte Ed25519 private key. Set a new increasing sequence for each release.

```sh
python -I -B cell.py sign vander.zip release.json signing.key 1
```

Distribute the ZIP and manifest together. Obtain the raw 32-byte public key through a separate authenticated channel. Keep signing.key off the target. Verify the release number against a current approved inventory and check the host clock. Setup and upgrade accept signatures issued within the last day. Running a previously installed release and explicitly rolling back do not require renewal. The local sequence counter survives rollback. A fresh installation or lost directory requires external replay and revocation checks. Withdrawn keys, a lost trust root, new package paths or changes to the bootstrap require independent reauthorization.

```sh
python -I -B cell.py setup node vander.zip release.json trusted.pub --guided
python -I -B cell.py serve node
```

Accept defaults for simulation on 127.0.0.1 port 8787. For unattended setup omit `--guided`. Set `--mode linux-dev` only on a development Linux host that passes the named workload probe. There is no automatic fallback. Configure concurrency with `--workers 1 --slots 2 --seconds 3 --retention 3600`. The installer validates these limits, exercises python-v1 in a disposable database, then creates demo-task in project demo with the default shadow tariff and the chosen cap. It generates a private administrator token in node/owner. This credential can issue scoped keys via POST /v1/keys. Use the [client guide](../clients/README.md) with scoped credentials. Never print the owner token in logs or give it to workloads. Protect node/cell.json against changes as it pins the public key and release history.

In another terminal run `python -I -B cell.py health node` to probe the UI, unauthorized API response and database. Schedule this command locally and alert on nonzero exit, low free space or growing pending audit deliveries. `python -I -B cell.py diagnose node` returns only local aggregates and works while stopped. Neither command proves worker isolation or successful delivery. Stop with Ctrl+C before maintenance. Avoid external writers. Abrupt termination may leave temporary extracted sources in the private parent.

## Signed Firecracker development cell

Use a trusted, unprivileged x86-64 Linux development account with KVM access, delegated user systemd scopes, CPU, memory and PID controllers, a static C compiler toolchain and at least 768 MiB temporary space. Stage the pinned Firecracker, jailer, guest kernel and guest modules separately. Keep them in a private directory outside both the application home and the checkout. Never put binaries, keys or customer data into the release ZIP. The jailer artifact is verified but unused. This mode runs only a fixed synthetic calculation with no production isolation claim.

Use the independently authenticated bootstrap scripts and signed ZIP described above. From the private vault run

```sh
python3 -I -B cell.py setup vm vander.zip release.json trusted.pub --mode firecracker-dev --assets ../dev-assets
python3 -I -B cell.py serve vm
```

Setup stages and verifies external assets and builds the workload initrd in temporary storage. It does not boot a guest. The controller creates a separate owner secret in vm/owner. Keep the owner secret private and the asset directory at its configured location. Open http://127.0.0.1:8787/overview and follow the Firecracker quickstart. Only the fixed summary-v1 workload is offered. A VM lives at most 45 seconds. Run `python3 -I -B cell.py health vm` while serving. The aggregate diagnostics include sample count, peak bytes and current KVM access. A successful health check alone cannot qualify execution.

Terminate all VMs and stop the controller before maintenance. Run the maintenance commands below with vm as the home. VM drain refuses unresolved sessions, revokes scoped credentials and clears retained operation frames. Backup verifies terminal VM samples, storage charges, balances and drained state. Missing settlement evidence requires manual reconciliation.

Enroll the VM recovery domain once with `python3 -I -B deletion.py /private/ledger.db` from the trusted distribution directory. Keep the external ledger separate from all cell homes and protect the printed head independently against rollback. After drain, `python3 -I -B cell.py erase-credential vm ID --ledger /private/ledger.db --head CURRENT_HEAD` erases a revoked credential digest and prints the new head. Save it and refresh the protected ledger backup before acknowledging deletion.

Restore to a new home with the same mode and external assets, a current signed release and `--restore backup.db BACKUP_DIGEST --ledger /private/ledger.db --head CURRENT_HEAD`. Always use the latest independently trusted deletion head, even for an older backup. Never substitute a fresh ledger for a lost one. Reconcile against independently retained settlement and deletion evidence before serving. VM updates are forward only. Rollback, backend conversion and V2 import are refused. To deploy a reviewed compatible older codebase, issue a new higher signed sequence without rewinding the database.

For a disposable acceptance drill, run `python3 -B distribution/accept_vm.py --assets ../dev-assets` from a reviewed clean Git checkout. This builds twice from index blobs, signs with ephemeral test keys, and runs the exact bootstrap and packaged client in an isolated temporary directory. It exercises health, guest computation, pause, restore, guest memory continuity, settlement, backup, forward activation, replay rejection, restore to a second home and uninstallation. Use `--setup-only` to omit the guest launch or `--package PATH` for an already authenticated release ZIP. The drill signs whatever trusted input it receives. It cannot establish provenance. The `--working-tree` option is solely for testing uncommitted development changes.

## Simulator and Linux worker maintenance with the signed bootstrap

Drain terminates remaining workspaces and revokes task keys. Export produces sensitive JSON Lines of organization, membership, usage, cost and audit data, excluding workspace contents and credentials. Protect exports as backups. Retain the backup digest separately. Sign the next package as above using sequence 2 and transfer it to the vault.

```sh
python -I -B cell.py drain node
python -I -B cell.py export node report.jsonl
python -I -B cell.py backup node backup.db
python -I -B cell.py upgrade node next.zip next.json
python -I -B cell.py diagnose node
```

Use the next signed sequence after the highest installed sequence. Upgrade verifies the installed archive, tests the new runtime, checks a drained database copy with both readers and atomically selects the new package and database in `cell.json`. The only grandfathered package is the exact V6 simulation or Linux worker bundle pinned in `upgrade.py`, for existing installations or a compatible rollback. New setups and incoming packages require current provenance. Use `python -I -B cell.py rollback node` to return once to the previous compatible code after draining. Rollback copies the latest state to a fresh database and restores its prior SQLite user_version marker. Both directions preserve writes and revocations. Incompatible schemas need a separate migration. Failed or interrupted attempts leave the last published pair authoritative. Run backup under the launcher lock to recover and inspect `migration.json` before retrying. Keep enough space for retained database generations and protect them as backups until uninstall. Restart with serve and check health. For recovery use `python -I -B cell.py setup recovered next.zip next.json trusted.pub --restore backup.db BACKUP_DIGEST` with a fresh signature, matching mode and limits. Follow the quarantine guidance below before starting the restored instance. A new owner is generated. Never run both copies against the same clients.

After drain and archival, `python -I -B cell.py uninstall node --delete-data` removes managed packages, owner, configuration and database. It refuses unknown files. This is logical deletion. Retire detached backups, exports and encryption keys separately under your retention policy.

## Legacy checksum-only simulator workflow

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

## Adjacent SQLite migration from ef1b262

That release predates the signed launcher. Stop admissions, drain all jobs and sandboxes, revoke keys and stop every writer under the previous release. Retain the stopped V2 installation and create a detached SQLite backup with the previous backup tool. Protect its digest separately. Obtain the new trusted bootstrap scripts, public key and signed release as described above. Run under the same private operator account, choosing a fresh destination.

```sh
python3 -I -B cell.py setup new-home v3.zip v3.json public --from-v2 --restore drained.db "$TRUSTED_SHA256"
python3 -I -B cell.py diagnose new-home
python3 -I -B cell.py backup new-home verified.db
```

Choose the original backend via `--mode`. The signed manifest authenticates application bytes. The operator must independently authenticate the backup digest. Only the exact historical schema and immutable triggers are supported. The importer rejects sidecars, unrevoked credentials, unfinished work, leftover workspace contents, inconsistent balances and legacy refunds. Pending outbox rows remain pending. New tables and triggers are added on a private copy. Historical journal entries remain unchanged. No synthetic hold movements are created. Legacy tasks remain ineligible for statement archival when movement evidence is absent. Use new tasks for archival.

For an already managed cell carrying a signed prior schema package, use `upgrade HOME v3.zip v3.json --from-v2` under the launcher lock. The old signed schema and adjacent sequence are checked. Activation switches the configuration to data-v3.db after validating its copy. The old data.db stays untouched. A failure before publication leaves the old configuration active. Preserve any unreferenced candidate for inspection.

Before cutover compare ledger totals, revoked keys and backup evidence. If validation fails, leave the new installation offline and restart only the stopped V2 installation with its original files. Once new writes are accepted, repair forward. The launcher refuses cross-schema rollback. Never replay the prior installation over newer data. Explicit uninstall deletes managed copies, so retain an independent backup.

Run `python3 -B -m unittest distribution.test_cell distribution.test_release`. The migration test constructs a populated historical schema fixture and a separately signed managed fixture. It checks refusal cases, unchanged source digest, ledger equality, revoked credentials, missing movement rejection and rollback refusal. It does not run the old server or exercise live PostgreSQL migration.
