# R049 · Local encrypted recording

The browser and private desktop servers accept an optional recording store. The standalone commands keep persistence off. Existing review grants still use the in-memory ring. An owner must separately select encrypted recording, and the viewer must choose Start recording. The viewer sees a storage notice before starting. Pause retains previous frames. Revoking, replacing the invitation or stopping the server clears access and deletes the clip.

## Embedding

Use Python with cryptography installed. Supply a private, local SQLite path and a separate random 32-byte key from the embedding service. Run one service and one Session per database, with a reliable wall clock. The caller owns authentication and must derive tenant and actor from trusted context. The existing loopback servers use fixed lab identities.

```python
from contextlib import closing
from interactive import live, desktop
from interactive.recording import Recording

def run_private_viewer(path, key, owner_secret, guest=False):
    source = "guest" if guest else "browser"
    service = desktop if guest else live
    with closing(Recording(path, key, "lab", "owner", source, retention=60)) as store:
        service.serve(owner_secret, archive=store)
```

Owner POST /persist creates a 60-second invitation. The earlier of the invitation deadline and configured retention (1–300 seconds from consent) ends access. Session.watch_expiry sweeps every 100 ms while running. Reads check expiry again after decryption. An offline database is swept on reopening. A trusted embedding service can also call store.sweep(). Use separate paths and keys for each owner and source.

The store keeps the latest 16 requested PNG frames, each bounded to 1 MiB. Each frame uses AES-256-GCM with an independent random 96-bit nonce. Associated data binds tenant, owner, source, random clip ID, deadline and frame number. A transaction commits ciphertext, sequence and eviction together. The database stores binding, timestamps, clip state, counts and activity history in plaintext. The history survives deletion and excludes frame data and access tokens. Secure deletion in SQLite cannot erase independent backups or storage snapshots.

After interruption, reopen with the original binding and key before creating another invitation. The store marks the clip interrupted. No grant survives restart. A trusted owner can call store.recover(tenant, actor) for the remaining frames, store.delete(tenant, actor) for immediate deletion and store.history(tenant, actor) for the activity sequence. Recovery is read-only and preserves the original deadline. An owner should review an unexpected interruption before restarting the service. Keep database metadata and filesystem permissions under trusted control. Independent privacy review, key custody, audit retention and real guest qualification remain open.

## Local checks

```sh
python -B -m unittest -v interactive.test_recording interactive.test_session
node --test interactive/session.test.ts
node --check interactive/viewer.js
```

The Windows run passed 15 Python tests, two Node tests and the syntax check. Loopback tests used both HTTP handlers with synthetic frame callbacks. A child process committed one encrypted frame, began a deletion and exited abruptly. Reopening restored the committed frame and rejected the old viewer. Other checks exercised unauthorized persistence, owner isolation, pause, eviction, ciphertext substitution, expiry during playback, revocation during capture and deletion. These tests did not boot a VM, launch Edge or access a real desktop.
