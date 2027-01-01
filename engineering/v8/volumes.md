# R052 · File trees on disposable development guests

[GuestVolumes](../../builds/guest_volume.py) persists a bounded tree of regular files per tenant volume in private SQLite. Each operation boots a fresh Firecracker guest. The [guest init](../../builds/guest_volume_init.c) mounts a new 1 MiB tmpfs with noexec, nodev, nosuid and an inode ceiling inside the VM, then drops groups and runs the fixed Python [worker](../../builds/guest_volume_worker.py) as UID and GID 65534 with no new privileges. The worker checks its identity, mount flags, distinct backing device and empty directory before accepting any bytes. A private vsock transfers the previous committed tree and its edits from the controller. The guest never receives a path to the backing database or a host filesystem mount.

## Trusted operator API

Use an authenticated tenant identifier supplied by trusted controller code. The local library does not authenticate callers. Do not expose a caller-selected tenant or the database. Use a dedicated short private scratch directory, such as a freshly created mode 0700 directory under /tmp, and reuse it for the same database on recovery. Keep the database outside that directory.

- Call GuestVolumes(path).create(tenant, volume, quota) once with a logical byte ceiling from 1 through 131072. IDs use lowercase ASCII letters, digits and hyphens.
- Run smoke.bounded_unit() in a new delegated scope before entering smoke.delegated(). Pass its scope to apply(scope, assets, scratch, tenant, volume, operation, edits, action). Each operation uses a fresh 32-character lowercase hexadecimal request ID. Retry the same request after a lost response. Conflicting reuse fails.
- Use sync with a dictionary mapping relative paths to bytes or None for removal. Up to 32 regular files, four path components of at most 40 characters, 32768 bytes per file. Parent directories are implicit. No links, permission metadata, empty directory persistence or direct host paths. File/directory collisions fail closed.
- Use report to process orders/input.csv with header sku,quantity and uppercase SKU names. The signed Python package scores the sum and writes reports/order.json. Use upgrade or rollback with an empty edit set to verify the complete tree under the other approved image before publishing the new version. Use read(tenant, volume) to inspect committed bytes.
- Inspect the returned epoch, used_bytes, quota, checksum, version, catalog, package, builder, OCI image, layer and final initrd digests. The controller verifies the exact expected bytes for every output before publication. Accounting covers file payloads only. It excludes the SQLite journal, request history, filesystem allocation and time-based prices.

The existing [isolated layer builder](../../builds/volume.py) verifies the pinned synthetic Ed25519 catalog, stages the Python runtime and builds the exact layer inside Bubblewrap. The controller checks the allowlisted manifest and layer, then packages those runtime files with the fixed guest worker, module pins and init. The signed score package is reused. The OCI fixture's numeric entrypoint is replaced in the derived guest image. Separate whole-initrd pins cover both derived versions. Rebuilding under a different compiler, library set or source encoding requires digest review. No generated image or runtime binary ships in this change.

## Recovery and evidence

The dedicated store uses one immediate SQLite writer transaction across admission, VM execution, output verification, confirmed VMM teardown, epoch advancement and receipt publication. A failed transaction cannot publish guest writes. This serializes unrelated volumes in the same store. A new controller checks for staging folders in its random database namespace under the same private scratch directory. It accepts only known filenames and requires absence of the previous systemd scope before removing residual staging. A live or uncertain prior scope blocks reuse. Never use this path for unrelated files.

Run in an ordinary Ubuntu WSL2 session with KVM, Bubblewrap, static GCC, pinned local Python and development assets, and user systemd delegation.

```sh
VANDER_VOLUME_TEST=1 VANDER_GUEST_VOLUME=1 VANDER_CELL_ASSETS=/absolute/path/to/assets \
  python3 -B -m unittest -v builds.test_guest_volume builds.test_volume
```

Six tests passed without skips. The [integration test](../../builds/test_guest_volume.py) exercised six VM boots. The first process exited deliberately after VMM teardown but before cleanup and publication. Reopening the database yielded no writer, epoch zero and an empty tree. A second process cleared the old staging files, committed five operations and finished with empty scratch. It retained a binary file through remounts, deleted a nested Markdown file, added JSON settings and produced scores 10, 20 and 10 from the same CSV across upgrade and rollback. Cross-tenant access, path traversal, quota excess, operation conflict and changed snapshot metadata were refused. A separate volume stayed empty.

**Qualification limits.** The tests cover restoration of the committed tree into a fresh guest. They do not cover a live VM memory snapshot or a power loss during image building. The temporary builder and host toolchain are trusted. No public provisioning endpoint, untrusted code, customer data, shared block device, distributed writer fence, encrypted backup or production storage billing was exercised. Hardware isolation, distribution rights and production qualification remain open.
