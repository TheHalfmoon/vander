# R040 | Lifecycle-bound synthetic network leases

**Development evidence only. R040 remains partial.** A trusted controller opens one
isolated Linux loopback network per local Firecracker sandbox. The network client
runs under bubblewrap. Firecracker itself has no NIC on this network. A controller
may supply the fixed package as data through the existing revision-checked file
API. Nothing in this adapter enables general internet access or changes preboot
admission.

## Reproduction

Run from a Linux checkout as an ordinary user with the existing development
assets, delegated scopes, KVM and bubblewrap available.

```sh
VANDER_CELL_ASSETS=/absolute/path/to/assets python3 -B -m unittest -v edge.test_guest_network
```

The operator calls `GuestNetworks.attach(owner, sandbox, key_id)` in a context.
The key must own the VM session and retain read and file scopes. A new lease
starts denied. Explicit enablement allows just the synthetic package DNS name
and fixed mirror request. No caller-selected address or URL is accepted.
Rollback restores the preceding policy. Use one trusted broker and one dedicated
SQLite database. Always leave the context before closing the database.

The broker checks control records and the observed boot, scope, session epoch
and sandbox revision at authorization and before returning data. A 100 ms
watch loop also revokes idle leases on loss of eligibility. Active jobs can
invalidate the observation. Pause, expiry, revocation and termination require
fresh eligibility. The durable epoch fence prevents reopening the same
revision, including after early close or a failed setup. Resume with a new
revision requires explicit enrollment. Forked guests inherit no network grants.

## Local checks

Both tests passed on Ubuntu WSL2 with an unprivileged account. The fork test
rejects a different credential in the same task and a duplicate attachment.
It exercises default denial, enable, disable and rollback, transfers a package
into the sandbox as a JSON array of bytes, pauses, forks and resumes. Two
distinct namespaces serve eight concurrent requests across four threads.
Stopping the child reaps its network while the parent can still fetch. The
guest computes the expected sum from the staged data. Ten successful sends
account for 170 bytes across the task. A separate test revokes the owner
credential, checks immediate denial and confirms network and VM teardown.

The edge audit correlates namespace open and close, policy changes, DNS
decisions, grants and sends by workload hash. The transfer counter covers
authorized payload bytes, including a possible failed delivery. It excludes
wire overhead and is unsuitable for settlement. Control and edge transactions
are separate. An in-flight local send can race a lifecycle change. A successful
check cannot guarantee future authorization.

Production qualification still requires preboot isolation proof, a supported
guest data path, cross-tenant enforcement on that path, atomic lifecycle
fencing, restart and failure qualification, and reconciled usage. These tests
provide no evidence for public routing, guest-originated packets or production
host isolation.
