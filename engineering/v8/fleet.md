# R054 · Offline rolling installation and boot checks

[DevelopmentFleet](../../runtime/fleet_install.py) extends the signed [rollout state machine](../../runtime/deploy.py) for a disposable, ordinary-user Ubuntu host. Two private development installations share a physical kernel. Their boot identities bind each local name to the observed Linux boot ID. They have zero scheduling capacity, no production registration and no customer traffic. The two homes are exercised in sequence. This test establishes no cross-host availability.

## Exercise

Use a clean, complete Linux checkout, ordinary KVM access, delegated systemd user scopes and separately verified Firecracker development assets. Build the predecessor from Git commit c9cef953fa89ab17ff006e4e5c3997290300ecc6 with its own distribution.manage.bundle over all present ALLOWED files. Use the deterministic ZIP without modification. The launcher requires SHA-256 11d8927b43a4bf0458418c4dd14a37fc7861cd1e8fefbdaeb44bdd0f626f90e1. It builds the distinct current package from the running checkout and verifies both archives. Use a private working directory for output.

```sh
export VANDER_CELL_ASSETS=/absolute/path/to/assets
export VANDER_FLEET_PREVIOUS=/absolute/path/to/previous-c9cef95.zip
python3 -B -m unittest -v runtime.test_fleet_install runtime.test_deploy
python3 -B -m runtime.fleet_install "$VANDER_CELL_ASSETS" "$VANDER_FLEET_PREVIOUS" > fleet.json
```

The second command repeats the live exercise and emits the signed evidence. A successful run returns 13 contiguous operator-authorized events and six distinct guest records. Repeated runs produce different ephemeral keys, challenges, sandbox IDs and timing measurements.

## How a host returns to service

1. Generate separate offline release and fleet operator keys. Sign predecessor, current and predecessor again at increasing release sequences 1, 2 and 3. The return to previous bytes keeps the highest sequence advancing and preserves the database.
2. Start an observer process per installation. Each generates an independent in-memory signing key and exposes only its public key to the controller. Pin these keys and the operator identity in the dedicated rollout database. Bootstrap the previous release in both homes and verify both before committing membership.
3. Authorize an upgrade, drain one home, check outstanding allocations and run the installed cell's drain. The operator CLI validates the package, signature and development template and publishes the candidate. On the first upgrade, deliberately close and reopen the rollout database after installation but before confirmation. Confirm that the intended target and drain are durable. The observer rechecks the actual selected package without submitting a second install.
4. The observer verifies the signed operator request, active sequence, independent release key, archive contents and digest. It launches the installed service and checks the HTTP health probe and Firecracker mode. A fresh task credential writes eight randomly selected integers to a new guest and runs json-summary. The observer checks all returned fields, stops the guest, verifies zero holds and revokes the credential.
5. The observer requires a clean server exit, successful drain, an empty scope, matching kernel boot, valid guardian fence, positive CPU measurement, zero PIDs and an additional terminated box. It signs both the existing installed-and-empty receipt and the detailed boot evidence bound to this operation. The controller verifies both, rejects stale evidence and commits evidence and rollout state atomically. Repeat on the other home before finishing. Apply the same process to the signed return release.
6. Replay the journal signatures and ensure each bootstrap and confirmation has the expected host evidence. The output contains public verification keys, operation bodies, signatures, signed boot evidence and confirmation receipts. Protect the original key enrollment separately for any independent audit. The export itself is not a trusted key directory.

## Results and limits

All seven [installation](../../runtime/test_fleet_install.py) and [rollout](../../runtime/test_deploy.py) tests passed on Ubuntu WSL2 with no skips. Each home accumulated one, two and then three terminated guests, including successful new work after return to prior bytes. Tests also covered changed evidence, wrong boot, stale heartbeat, stale proof, missing observation, unsettled reservations, interrupted rollback and process exit inside an audit transaction.

The live interruption closes and reopens the database with its observer processes still running. Whole-machine failure, long-lived key custody, observer replacement and remote host recovery remain unqualified. The local controller owns all homes and uses the same OS account as its observers. These checks provide process separation within one trust domain. They cannot establish independent hardware attestation, hostile operator resistance, production traffic fencing or physical fleet performance. A missing boot or a changed key requires explicit enrollment recovery. Do not force a confirmation or lower a sequence.
