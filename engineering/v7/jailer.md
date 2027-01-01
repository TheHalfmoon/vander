# R039 | Jailer and tenant isolation

**Partial. Keep launch on HOLD.** The [planner, reservation journal and probe](../../runtime/jailer.py) run without elevated permissions. The probe uses upstream Jailer v1.19.0. Only the refusal path ran on WSL. No VM, privileged helper, host policy change or tenant workload was involved.

## Replay

Run in the repository as an ordinary Ubuntu user with the pinned development assets.

```sh
python3 -B -m runtime.jailer ../dev-assets
VANDER_CELL_ASSETS=../dev-assets python3 -B -m unittest runtime.jailer_test runtime.test_coordinator runtime.test_firecracker
```

On WSL2 6.18.33.1-microsoft-standard-WSL2, uid 1000, 25 tests passed. The binary SHA-256 values matched [the release lock](../../supply/components.lock.json).

| Observation | Result |
| --- | --- |
| Jailer | `774afbfb220a3eceadaf33175076ae7cfcfb00ddef9d862091b0f56ab1eb51d6` |
| Firecracker, staged only | `2f356bb4eeb6b2a2d7985825f68d88025a15d61b3018143c641c692de9da7c7a` |
| System cgroup v2 controllers | cpu, memory, pids and io present |
| User service controllers and subtree | cpu, memory and pids only |
| Host preflight | Missing `/sys/fs/cgroup/vander` caused QUARANTINE in the disposable journal |
| Inline io.max | Exit 1, CgroupFormat |
| Full argument vector in a private temporary directory | Exit 1, ChangeFileOwner/EPERM on the empty destination |
| Cleanup | Private tree gone and no probe cgroup present |

The [tests](../../runtime/jailer_test.py) use SQLite to check atomic UID and GID uniqueness, execution and limit binding, consumed starts, restart and quarantine. Fixture files exercise descendant counts, freezing, per-thread isolation and residue checks. The cleanup success test substitutes the independent fence and removal observations. No privileged cleanup or measured throttling was demonstrated.

## Operator handoff

1. On one authorized disposable Linux host, have the operator reserve a dedicated range of UIDs and GIDs above or equal to 100000, excluded from other allocators and unrelated host accounts. One trusted supervisor owns one private, durable Reservations database for the entire host. Reserve each execution with its approved Plan. Retain assignments across restarts and retirement. The database prevents local collisions only. It cannot reserve OS identities or prevent rollback by a host administrator.
2. An authorized host administrator must provision a root-controlled cgroup v2 subtree at `/sys/fs/cgroup/vander` with cpu, memory, pids and io enabled, and an empty domain leaf for each identity. Resolve the actual backing block device and install Plan.limits there, including finite read and write byte and operation rates. Inline io.max fails in the pinned parser. [V6](../v6/jailer.md) documents its behavior. User-service delegation alone cannot authorize Jailer. Do not grant capabilities or sudo to the controller.
3. Install the locked tools at `/opt/vander/v1.19.0` and provision the private jail base at `/srv/vander/firecracker`. Call prepare_once after leaf provisioning. The one-shot readback checks mount layout, ownership, delegation, limits, empty membership, boot and tools. Failure consumes the attempt. Even success returns HOLD.
4. A separate authorized guardian still needs to implement and qualify privileged execution, own paths and descriptors across exec, clear inherited groups, enforce network denial, bind the authenticated peer to a fenced process, and repeat Plan.verify_scope(pid) before admission. This checks a single process, every observed thread's IDs, capabilities, no-new-privileges and seccomp state, nested PID namespace, dedicated leaf limits and CPU usage. Readback cannot establish filter content, race freedom or isolation under load.
5. Exercise two principals concurrently on that host. Verify cross-tenant access denial and actual CPU, memory, PID and backing-device throttling under contention. Interrupt startup and the supervisor. Have an independent guardian fence all owners, reap descendants, dispose of private resources and remove the jail and leaf. Call confirm_cleanup with a trusted fence callback bound to the exact Launch. Unconfirmed fencing, a changed boot, missing hierarchy or residue keeps the claim quarantined. Preserve the journal for investigation.

The production [guardian client](../../runtime/guardian.py) and release gate remain unchanged. The required privileged guardian service, positive execution, independent review and host qualification remain open.
