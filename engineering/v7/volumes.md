# R052 Isolated fixture builder and verified volumes

On the pinned Ubuntu amd64 profile from [R046](catalog.md), run as an
unprivileged user with Bubblewrap, prlimit and user namespaces available.

```sh
VANDER_VOLUME_TEST=1 VANDER_CATALOG_TEST=1 python3 -B -m unittest -v builds.test_volume builds.test_policy builds.test_catalog
```

On WSL Ubuntu all ten tests passed with both flags enabled. Ordinary discovery
skips the Linux exercises. The tests observed the CPU and address space limits
inside the namespace, checked network interfaces and verified that an oversized
write failed at exactly 16 MiB.

## Fixture contract

The trusted application opens `FixtureVolumes(path)` in `builds.volume` on a
private SQLite file. It supplies the authenticated tenant and provisions a new
volume with `provision(tenant, volume)`. Use `change(tenant, volume, action)`
with `run`, `upgrade`, `rollback` or `delete`, then call `close()`. Never expose
the raw lease methods or SQL connection to a tenant.

The builder checks the catalog signature, package and runtime bytes. Inside
Bubblewrap a fixed Python program writes a deterministic USTAR root filesystem
from read-only inputs. The host compares every byte before assembling the OCI
config and manifest and checking the pinned manifest digest with
`verify_image`. The two pins come from local controlled builds. The database
stores the layer and a receipt with catalog, package, builder, layer and image
digests. The host regenerates the metadata and validates the receipt before
execution. Updating the fixture requires reviewing the signed inputs and
regenerating the image pins.

Both guest processes use private namespaces and dropped capabilities. The
limits are three CPU seconds, ten seconds wall time, 128 MiB address space,
64 file descriptors, no core dumps and a per-file cap of 16 MiB for builds
or 32 bytes during execution. These limits cover the guest, excluding trusted
host staging and SQLite.

A tenant-scoped exclusive lease gates the private writable bind mount at
`/data`. The volume holds a single decimal total. Only the expected score
increment commits to SQLite after the guest exits. Upgrade and rollback probes
discard their changes. In the lifecycle test the total reached 21, survived
a failed upgrade and reopen, reached 63 with v2, then 84 after rollback to
v1. The suite rejects foreign tenants, concurrent writers, reused rollback,
unapproved images and modified receipts, layers and snapshots. Deletion removes
the lease row, image history and snapshot. Temporary trees are scoped to each
operation.

For run, upgrade and rollback pass a fresh 32-character lowercase hexadecimal operation string and retain it for retries. A saved receipt survives a lost response. Keys are scoped to that tenant volume until deletion. The subprocess test exits immediately after commit and verifies replay without a second increment. A different action with the same key fails.

This is a single-host trusted Python fixture. The checksum detects accidental
damage. A malicious database owner can rewrite state. The transaction now couples writer claim, publication and release. The guest only sees a private copy. An abrupt process exit during upgrade must roll back the claim and retain the last committed total. A crash may leave temporary files requiring operator cleanup after confirming guest
exit. SQLite deletion does not guarantee secure erasure. No arbitrary build
recipes, uploaded workloads, general-purpose volumes or VM isolation were
tested.
