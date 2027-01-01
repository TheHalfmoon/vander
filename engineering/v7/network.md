# R040 · Controlled network namespaces

From the repository root, use an ordinary Linux user with unprivileged namespaces, Python 3.11+ and Bubblewrap installed at `/usr/bin/bwrap`.

```sh
python3 -B -W error -m unittest -v edge.test_netns edge.test_policy edge.test_gateway
```

Ubuntu WSL with Bubblewrap 0.11.1 executed 23 tests successfully, including all five [namespace cases](../../edge/test_netns.py). A platform skip gives no namespace evidence. No VM, host firewall edits, public DNS, external packets or elevated host privileges are required.

## Scope and trust

[PackageNetwork](../../edge/netns.py) wraps one admitted [Edge workload](../../edge/policy.py) and a principal supplied by the trusted controller. Use one context manager per execution. The [fixed peer](../../edge/netns_probe.py) runs with dropped capabilities in a new network namespace. The controller checks its namespace inode and requires exactly one loopback interface. The peer passes bound UDP and TCP descriptors to the controller over a private socket pair, then closes its own listener copies. The controller can serve these sockets without joining the namespace. The peer receives no host network socket, policy credential or arbitrary forwarding method.

* Each namespace begins deny-only. The DNS listener on loopback port 1053 accepts a single exact A query for `packages.vander.invalid` and returns a zero-TTL loopback pin. Other queries receive REFUSED. No resolver forwards questions.
* TCP port 8080 accepts one bounded, newline-terminated GET for the exact synthetic package URL, followed by write shutdown. Authorization is independent of DNS. The broker uses the existing one-use grant, pinned documentation address, challenge, rate limit, task quota and audit transaction. The address is a policy input only. The package bytes come from the controller's in-memory mirror.
* The controller calls `configure(True)` to allow the package or `configure(False)` to deny it. `rollback()` restores the previous configuration once. For emergency containment call `revoke()` and exit the context. Revocation is terminal. A fresh execution needs a higher epoch. The policy lock serializes final delivery and revocation. Already released bytes cannot be recalled.
* Per-instance counters track DNS and package decisions, changes, rollback, revocation, peer exit, faults and cleanup. Edge keeps the existing SQLite grant and delivery audit. The fixture uses an in-memory database. Unexpected peer exit drops admission. Context exit closes listeners, joins the broker thread and reaps the child.

After independent review, a sixth namespace test independently decoded DNS header fields and the address record, then simulated a failed transport. Package quota is consumed on authorization. Separate audit events record local authorization, send completion and send failure. Completion means the local socket accepted the bytes. Only the peer can attest receipt. The 24 network and 25 Jailer/runtime tests passed together with the pinned asset environment set.

## Observations and limits

Concurrent tenants bound identical addresses in distinct namespaces. A live host loopback listener was unreachable. Route lookups for private, metadata, documentation and IPv6 addresses returned ENETUNREACH without sending packets. Tests repeated these checks across policy changes, rollback, revocation, replacement, expiry and shutdown. Revocation during a partially framed TCP exchange withheld all bytes and left the task uncharged. The first version used a single timed receive that completed before write shutdown. The regression exposed premature delivery. A bounded read loop now requires EOF before authorization.

This is Linux process isolation for controlled synthetic traffic. Admission evidence and membership are test inputs. Production host attestation, arbitrary guest integration, real internet routing, external monitoring and independent security qualification remain open. Keep deployment networking disabled.
