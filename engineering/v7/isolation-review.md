# Independent review of R039 and R040

Reviewed 0cb0797 and 960b54d at HEAD 960b54d, including the engineering notes, changed code, test assertions, distribution manifest, underlying Journal, measure and Edge operations. No blocking discrepancy found within the stated limited scope. Keep production launch on HOLD and deployment networking disabled.

## R039

The SQLite transaction pairs each claim with a unique UID, GID and serialized limits. Journal.begin consumes the matching reservation before preflight. A failed preflight moves to QUARANTINE. Cleanup marks the record quarantined before requesting exact boolean fence confirmation and checking the boot, hierarchy and absence of both paths. Preparation returns HOLD. The positive path for real host execution, guardian fencing and resource enforcement remains unqualified. Temporary file fixtures cover selected leaf and per-thread properties. They do not verify real kernel throttling or concurrent process identity. The binary refusal result in the original notes was not independently replayed here.

## R040

The fixed peer, private loopback listeners, default denial, EOF requirement, Edge lock, epoch checks and terminal revocation support the controlled demonstration. The manifest lists both modules and the tests. No production route was introduced. Namespace tests use a trusted admission fixture and two live peers with sequential probe assertions. They do not establish concurrent load performance or guest integration.

Accounting caveat for operators — edge/policy.py Edge.package commits authorization and quota before edge/netns.py calls sendall. A package audit row represents authorization and charged bytes. It does not confirm receipt. Local denials before grant issuance only increment in-memory counters. Add explicit assertions for the audit rows, failed-send accounting and local denials before treating these counters as delivery evidence. The namespace test uses the implementation DNS constants as its expected bytes, so an independent decoder would improve coverage of wire semantics.

## Independent retest

Ubuntu WSL user 1000. Used an outer Bubblewrap with all namespaces unshared, all capabilities dropped, a read-only repository, temporary /tmp, private /dev and cleared environment. The host-loopback fixture was confined to the outer namespace. The five network cases ran in additional nested namespaces. No VM, privileged invocation, host configuration, external service or PostgreSQL was used.

```sh
/usr/bin/bwrap --unshare-all --die-with-parent --clearenv --setenv PATH /usr/bin --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 --proc /proc --dev /dev --tmpfs /tmp --ro-bind . /repo --chdir /repo --cap-drop ALL /usr/bin/python3 -B -W error -m unittest edge.test_netns edge.test_policy edge.test_gateway runtime.jailer_test runtime.test_coordinator runtime.test_firecracker
```

48 discovered in 1.394 s. R040 passed 23/23 including all five namespace cases. R039 passed 24/25 with only test_denied skipped because VANDER_CELL_ASSETS was unset. No failures.

A separate in-memory NamespaceTests fixture used the same outer confinement. Default-denied GET, enabled GET and revoked GET produced empty, 17-byte and empty payloads. Assertions passed on two package-deny counts, one 17-byte transfer total, and the ordered audit tail of issue-package, package and revoke for that workload. The test run left the repository clean.

## Follow-up at 336b617

Ubuntu WSL uid 1000. The edge and runtime sources matched 336b617. Unrelated concurrent edits in control, distribution and engineering were left untouched. Both development binaries matched the SHA-256 values in engineering/v7/jailer.md. The Jailer probe also verifies the release lock.

```sh
wsl -d Ubuntu --exec env VANDER_CELL_ASSETS=../dev-assets python3 -B -m unittest edge.test_netns edge.test_policy edge.test_gateway runtime.jailer_test runtime.test_coordinator runtime.test_firecracker
```

49/49 passed in 1.727 s with no skips. R039 passed 25 and R040 passed 24. A separate verbose rerun confirmed test_denied and test_dns_wire_and_failed_transfer passed individually. The pinned Jailer refusal reached ChangeFileOwner/EPERM and checked quarantine, cleanup and HOLD. Firecracker was staged only.

The new test decodes the DNS response header and final A record, checks a zero TTL and loopback answer, and uses a mocked BrokenPipeError to verify failed sends retain the 17-byte charge. A separate nested Bubblewrap run confirmed default denial, success and revoked denial produced ordered mirror-authorized (0,0), mirror-authorized (1,17), mirror-sent (1,17) and mirror-authorized (0,0), with just 17 bytes charged. This supersedes the earlier finding on local package denials. A successful send remains a local socket observation. The audit writes are separate transactions, so interruption may leave the send outcome unknown. Existing host and production qualification limits still apply.
