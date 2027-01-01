# W04 and W06 · Jailer and cgroup v2 preparation

**Production launch remains on HOLD.** The [read-only planner and refusal probe](../../runtime/jailer.py) exercise the pinned upstream x86-64 Jailer and prepare an operator contract for the existing [guardian](../../runtime/guardian.py). The trusted development VM continues using its separate unprivileged user scope. No privileged daemon, cgroup mutation, host namespace change or guest launch is authorized by the planner.

## Reproduce the observed refusal

Use the [pinned Ubuntu fixture](../v3/wsl.md) and an ordinary Linux user without capabilities. The probe stages both tools privately, verifies [release member pins](../../supply/components.lock.json) on their final bytes and checks the Jailer version plus its full help digest. It uses a fresh random identity, a nonexistent cgroup path and disposable jail root. It rejects effective, real or saved root IDs and capability-bearing callers. The synthetic device in this negative parser test is never configured.

```sh
python3 -B -m runtime.jailer ../dev-assets
VANDER_CELL_ASSETS=../dev-assets python3 -B -m unittest runtime.jailer_test runtime.test_coordinator runtime.test_firecracker
```

Ubuntu WSL2, uid 1000, 1 January 2027. All 21 tests passed. Observed version 1.19.0, Jailer SHA-256 `774afbfb220a3eceadaf33175076ae7cfcfb00ddef9d862091b0f56ab1eb51d6`, help stdout SHA-256 `b63240b7dddae506620d55a5314baf921591197c4a3d5a04e541e088a7acef7d`. Both negative invocations exited 1. The full argument set reached ChangeFileOwner with EPERM on the empty executable destination. Firecracker did not execute. Cleanup succeeded.

## Why the leaf must be prepared separately

The [pinned upstream parser](https://github.com/firecracker-microvm/firecracker/blob/2877ca690fcb45557ec9322bd5cca36a5883d941/src/jailer/src/env.rs) splits a cgroup argument on every equals sign. A valid Linux directive such as `io.max=8:0 rbps=1048576` failed with CgroupFormat. With cgroup v2 and no individual cgroup arguments, Jailer writes its own PID to the named parent only if that path exists. A missing leaf can silently leave the process outside the intended limits.

The contract takes a unique journaled Launch, reserved host UID and GID of at least 100000, one operator-verified backing device and finite read/write byte and operation limits. It expects an independent privileged guardian to create an empty leaf at `/sys/fs/cgroup/vander/<identity>` and apply all values from `Plan.limits`. They match the [physical trial](../../runtime/trial.py) with CPU quota 200000 per 100000 µs, zero burst, 4352 MiB memory, zero swap and 256 tasks. The leaf must expose exactly the requested I/O policy. Stacked storage or multiple backing devices require a separately qualified mapping. No default I/O price or fair-share assumption is made.

1. The guardian must retain exclusive ownership of the leaf, jail and approved tools. Call `Plan.prepare()` to check boot, limits, empty membership, filesystem ownership, absence of a stale jail and both installed binary hashes. Its output always carries HOLD. Path checks alone cannot protect a later privileged exec against concurrent replacement.
2. The argument vector targets `/opt/vander/v1.19.0`, chroot base `/srv/vander`, the existing execution identity, a new PID namespace and `/api.socket` within the jail. No shell, daemon mode or seccomp opt-out is included. No process starts from this vector here.
3. Before any API mutation a qualified guardian must bind the live peer to this execution and recheck process membership. `Plan.verify_scope(pid)` reads the real host PID's credentials, effective capabilities, seccomp mode, namespace PID, cgroup path, exact leaf limits, sole membership and CPU counter. Obtain that PID independently from the authenticated peer and fenced process identity. Never assume the launcher PID survives creation of a new PID namespace.
4. Missing controllers, an unexpected process, unreadable state or a change after inspection must block admission and trigger the existing independent stop and quarantine procedure. Enforce host registration, release attestation, network denial, image integrity, grant expiry, watchdog and cleanup gates separately.

[Tests](../../runtime/jailer_test.py) cover schema limits, stale boot, path rejection, cgroup mismatches, privilege refusal and the live negative path. A privileged success run, effective I/O throttling under load, race-free privileged execution and independent tenant isolation remain unqualified.
