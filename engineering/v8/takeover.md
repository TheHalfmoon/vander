# R050 · Durable guest takeover

The [takeover supervisor](../../interactive/takeover.py) runs the existing
[guest panel](../../interactive/guest.py) behind the loopback HTTP handler.
The display and release form run inside Firecracker. Only the fixed version
field can receive input. The controller never exposes host keyboard or desktop
access. Keep external access and production charging on HOLD.

## Reproduction

Use the trusted development assets and an ordinary Ubuntu user with KVM,
delegated scopes and the guest build dependencies. Run from a Linux checkout.

    export VANDER_CELL_ASSETS=/absolute/path/to/assets
    export VANDER_TAKEOVER=1
    systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m unittest -v interactive.test_takeover

All four [tests](../../interactive/test_takeover.py) passed in WSL2. The live
test boots a graphical guest, denies a wrong owner and a reused invitation,
accepts one edit and observes changed PNG bytes. It kills the HTTP supervisor
with SIGKILL after the acknowledged edit and second frame. The parent reaps
the first VMM before provisioning the replacement. Generation two recovers
the same owner binding, committed version, prior audit and wallet. Old grants
and handles fail. A fresh view-only invitation cannot edit. Its PNG is byte
identical to the changed image. Revocation blocks the next frame. Both VMMs
exit, cgroup CPU time advances and the database contains none of the four
checked owner, invitation or viewer secrets.

## Operator and accounting contract

Use one private, local .sim database per lab operator, funded through the
[synthetic wallet](../../commercial/adapter.py) for test-1. After consent,
verification and a trial grant, call enroll(sim, owner) once with a high-entropy
owner secret. Retain that secret separately. A trusted parent owns the guest
context, starts supervise(sim, owner, page, ready, stop) with a fresh panel
and reaps the worker before replacing the panel. See the live fixture for the
fork and teardown sequence. Only one cooperating process holds the file lock.
Changed owners cannot recover. Recovery invalidates every prior invitation,
viewer handle and input permission. A new owner grant is mandatory.

The owner can grant view or view plus input. Recording is unavailable in
this profile. The owner audit response includes the latest 20 durable rows,
the generation, cumulative desktop debit and available balance. In the
database, generation and consent epoch identify the single synthetic viewer.
An input audit entry marks an attempt. An edit entry confirms the committed
new version. The test price is three micro-USD per accepted edit and one per
authorized frame. Each debit links to a wallet finish event. The reservation,
finish, acknowledged version and debit audit commit together. A failed edit
commit closes the session and leaves the previous version authoritative.
The three authorized frames and one edit cost six micro-USD. The remaining
trial balance was 1,999,994 micro-USD. No financial transaction occurred.

These prices cover actions only. They do not represent host cost. A disconnect
after commit can still incur the test debit. Requests lack a client retry ID.
No frame data is retained by this profile. The synthetic version is plaintext
in the trusted ledger. Never enter confidential data. Failures of the audit
writer close the gate. Recovery assumes an intact database, a trusted parent
that can fence the prior guest, and a fresh replacement display. Multi-host
fencing, external operator identity, general desktop recovery, independent
audit custody and production transport remain unqualified.
