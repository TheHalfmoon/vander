# R050 | Private guest desktop

From the repository root on x86-64 Ubuntu with KVM, delegated user systemd scopes,
the verified development assets, GCC, Xvfb, xkbcomp, X11/Xtst/libpng headers and
Python cryptography installed, run the offline check as a regular user.

```sh
systemd-run --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s \
  python3 -B -m interactive.guest_check ../dev-assets
```

To use the existing viewer, set VANDER_SESSION_OWNER privately to a fresh URL-safe
random token of 32–128 characters and substitute interactive.guest in the command.
Open the printed loopback address locally. The owner issues a one-use view or
control grant. Only the latter authorizes a validated release version and the
fixed Apply action. The control and recording grants replace each other. Owner
audit includes consent, join, input attempts, revocation and recovery. The API
shows the last 20 events in memory. The CLI defaults to ephemeral recording.
An embedding service can pass a guest-bound Recording to serve for encrypted
SQLite retention with explicit owner consent.

The host verifies Firecracker, kernel and module hashes, then assembles a private
initramfs using trusted local distribution binaries, libraries and keyboard data.
Only the guest loads modules. Guest PID 1 opens a host-only vsock listener, creates
a separate network namespace, drops privileges and runs Xvfb plus the X11 panel.
The VMM has one vCPU, 256 MiB guest RAM, no IP interface, disks or host mounts.
The mediator checks the Unix peer UID and PID and transports bounded PNGs and
fixed inputs. No host display or input device participates.

The shared VMM cgroup limits CPU to one core, memory to 1 GiB with swap disabled,
and tasks to 64. The supervisor checks a 20 CPU-second budget between requests
and reports cumulative VMM CPU and peak memory. Panel metrics reflect the latest
frame. The session targets 45 seconds including build, with a 60-second scope
limit. It accepts at most 512 POST requests, 32 edits and 120 new frames, reserving
1 MiB per capture against an 8 MiB PNG budget. Playback uses retained data.
These are laboratory limits. They exclude supervisor CPU and HTTP response bytes
from the VMM and PNG counters respectively.

The WSL Ubuntu live check obtained different frames before and after takeover,
killed the first VMM, required fresh authorization and reproduced the edited PNG
in the replacement guest. It exercised replay denial, revocation and the edit cap
across both boots. A separate persist grant captured an actual guest frame, paused
recording and replayed it byte for byte. The plaintext PNG was absent from SQLite.
Revocation emptied the frame table and denied further playback. Both VMM processes
were reaped.

Recovery is limited to one reboot and the last acknowledged field in supervisor
memory. It clears consent and recordings. This trusted synthetic panel has no
general shell access through the viewer, arbitrary keyboard forwarding, remote
identity service, durable takeover audit or recovery from supervisor loss. The
local X11 stack is unpinned and this lab path runs without a production jailer.
