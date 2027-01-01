# R054 Â· Offline fleet controller

Run `python -B -m unittest runtime.test_deploy -v` with cryptography >= 40. Use Deployment
as the sole writer over the R053 database. Inject a trusted fleet identifier, operator public
keys, boot-bound host public keys, clock and independent registration and fencing verifier.
Use distinct keys and a unique fleet identity for each initialized database. Protect the
database from direct writes and restoration to stale revisions.

1. Register healthy synthetic workers. Sign bootstrap to attest the initial release on an
   idle fleet. This fixes membership and lifecycle ownership. Use an inert package up to
   16 MiB. Before bootstrap, Deployment refuses reservations.
2. Sign each Operation.message() with the owning Ed25519 key. Include the next contiguous
   revision and expiry within 60 seconds. Fleet operations use empty host and boot values.
   Supply bytes matching the upgrade digest. The digest identifies the host release,
   independent of the guest image used by placement.
3. Drain one host by name and boot. Reconcile reservations and independently fence them
   before retirement or recovery. If the heartbeat expires, wait for same-boot recovery.
   For confirm, provide a host signature over `b"installed-and-empty\n" + op.message()`
   using a single newline byte after empty. Only then can the host accept reservations.
4. Repeat and finish only when all hosts have the target version and fresh heartbeats.
   To reverse an interrupted upgrade, sign rollback to the stable digest. Reconfirm any
   in-flight host at that digest before reverting other changed hosts. After completion,
   rollback selects the previous release. Read rollout, versions and fleet_events to resume
   after a lost reply. Successful operations and signatures commit with state changes.

Tests kill a child controller inside a SQLite transaction before the audit insert and
retry after recovery. Other tests reopen after committed drains and simulate host receipts.
This models control state and stores inert bytes. No installer runs, and synthetic receipts
do not attest physical host state. A permanently lost boot requires external replacement
and requalification. There is no automated authority transfer, independent audit archive,
production key management or multi-site fencing in this exercise.
