# BYOC and Private · W15 disconnected operator rehearsal

Run `python -B -m unittest -v byoc.test_operator` from the repository root. Requires Python 3.11+ and an independently supplied cryptography library with Ed25519 support and public_bytes_raw. The tests generate two disposable keys and use a temporary SQLite database. No provider credentials, network connection, permanent keys or deployment are needed.

## Operator procedure

1. In a private temporary directory create an Operator with the expected Policy, two distinct trusted public keys, a customer key availability callback and a fresh trusted_until timestamp. Supply revoked signer and package SHA-256 digests from a separately authenticated local inventory. Omitting the timestamp blocks changes.
2. Supply an authenticated issuer, account and group tuple to preflight. Use a private IPv4 network, separate operators and reviewers, customer key reference and outbound disabled. The operator validates declared values only. An external identity provider must verify the token and a provider adapter must enforce route tables and IAM.
3. Both signers independently sign Release.message(), which binds the policy, sequence, validity and artifact SHA-256. Transfer the inert package and signatures offline. Apply checks them again inside a write transaction and records bootstrap or upgrade. No package runs. For recovery issue a fresh higher sequence for an approved previous payload. Replaying a lower number is denied.
4. Restore merges missing synthetic records from a scope-bound backup with a separately trusted checksum. Erase retains tombstones across restarts and upgrades. Keep the database intact, including deletion and release history. A lost or rolled-back database requires independent recovery of both histories before any import. The reviewer can export successful actions using audit(), one JSON object per line.

## Evidence and limits

On 1 January 2027 all four tests passed on Windows Python 3.14.7 with cryptography 50.0.1 and Ubuntu WSL Python 3.14.4 with cryptography 46.0.5. One observed local two-record restore took 5,156,700 ns and 121,986 ns respectively. The Python socket constructor recorded zero calls during the drill. This is a unit-level observation, with no packet capture or recovery-time commitment. Failures include expired release or trust inventory, unavailable key, tamper, duplicate signature, revocation, policy drift in routing, unauthorized role and rollback. One deletion survived reopen and upgrade.

No live cloud resources, deployed patch, real SSO session, protected audit store, trusted clock, signed revocation feed, secret custody, encrypted backup, anti-rollback hardware, physical erasure or independent disaster recovery was demonstrated. The caller owns authenticated claims, trust inventory, key checks and backup digest. Keep enterprise deployment on HOLD until those controls and disconnected host drills are independently verified.
