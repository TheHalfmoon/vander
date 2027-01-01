# R049 · Enrolled browser and guest capture

[Clip](../../interactive/enrolled.py) joins the existing consent gate, AES-GCM frame ring and local owner-MFA enrollment. A trusted operator selects the page, source, project and two distinct authenticated identities. Both identities must already hold project owner credentials obtained through the [OIDC code flow](../../enterprise/oidc.py). The recording owner and designated viewer have separate clip rights. The viewer cannot recover, erase or start a new recording for the owner. The local profile deliberately offers no cross-project invitations, public URL, customer IdP or arbitrary desktop.

## Operator sequence

1. Provision a new private media path and a new key path in a separate private directory, one pair per recording. The service's SQLite control database must remain independent. Guard the recorder as a single writer.
2. Construct Clip(service, media, keys). Call enroll(owner_token, viewer_credential_id, source, page, seconds) only after the owner has granted explicit permission for this specific live page and viewer. Source must be browser or guest. Store the returned one-time invitation separately from the viewer credential. Retain clip.ref for recovery and deletion.
3. Run within clip.watching() to sweep retention and credential status independently of incoming requests. The viewer calls join with its own token and the invitation. Use record(token, handle, enabled) for start and pause, frame(token, handle) for a PNG and playback(token, handle) for the last 16 recorded frames. The trusted recorder rechecks both credentials, expiry, consent and recording version after each capture. Frame requests during a pause provide live viewing only. Calls use process-local interfaces on a trusted host.
4. Call withdraw(owner_token) to purge. Interruption via close() instead preserves encrypted frames until expiry. A replacement Clip must reopen(ref) and then recover(owner_token) using the original valid credential. Prior viewer handles and capture authority never resume. Restart the sweep after interruption. Retention is capped by both credentials and 120 seconds. While the service is down there is no background cleanup.
5. Keep media backups ciphertext-only. Exclude the key store from backups. The control audit commits withdrawal before attempting physical cleanup. A missing key store leaves withdrawal durable. Investigate every withdrawal without a matching erasure event and retry finish_erasure(ref) once custody returns. The retried operation nulls the matching secret and commits one completion event using a SQLite rollback journal across both databases. A completion event describes key deletion. It does not certify that all physical media copies have been overwritten.

## Reproduction

On Windows with Playwright for Python and Edge installed, run these commands from the checkout in PowerShell. The synthetic page runs in a fresh sandboxed, offline headless Chromium context. The fixture blocks routes, service workers, JavaScript and downloads. It opens no existing browser profile.

```powershell
$env:VANDER_BROWSER_CAPTURE='1'
python -B -m unittest -v interactive.test_enrolled interactive.test_recording interactive.test_session
```

In an ordinary Ubuntu WSL2 user session with KVM, the [guest desktop prerequisites](../../interactive/guest_image.py), a delegated systemd user scope and verified assets, run the other platform's case separately.

```sh
export VANDER_CELL_ASSETS=/absolute/path/to/verified/assets
export VANDER_GUEST_CAPTURE=1
systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s \
  python3 -B -m unittest -v interactive.test_enrolled.Enrolled.test_guest
```

Windows passed 21 cases with the guest case skipped. Ubuntu passed that case in a real Firecracker VM and observed zero remaining VMM tasks. Each [live source](../../interactive/test_enrolled.py) produced two different frames around a synthetic version edit. Both tests checked playback, encrypted storage, interruption, owner recovery, withdrawal, restoration of stale frame data and even a deliberately stale custody file. The retained control audit refused both restore attempts. Other cases covered invitation replay, offboarding, revocation while capturing, retention expiry, key-store outage and idempotent cleanup. The enrolled interruption test detaches the recorder. The lower-level recording test separately forces process exit. The identity provider, MFA assertions and test clock are synthetic.

**Limits.** The operator and control audit remain trusted. This mechanism cannot protect a raw copy of the decryption key paired with ciphertext, a rollback of all stores together or frames retained by viewers. Use isolated custody and an independent deletion ledger before production. Database transactions for frame writes and control audit are separate. A capture interrupted between them can leave a retained frame without a completed control audit event. This profile records requested PNG frames only. Production ingress, general video recording and backup-provider erasure remain unqualified.

## Detached withdrawal and expiry

The control audit records the owner binding fingerprint and deadline. For a detached recording call Clip.retire(ref, owner_token=token) using the original valid credential. At or after the deadline a trusted cleanup process can call retire(ref) without viewer or owner access. This works without the media file. If key custody is unavailable the committed withdrawal remains authoritative. Retry finish_erasure(ref) after recovering custody. No automatic scheduler runs while the service is offline.

After the correction 23 tests passed on Windows with one guest-only skip. The skipped test passed separately on Ubuntu WSL2 with Firecracker. Both detached cases verified NULL key material and refused reopening after restoration of the old media.
