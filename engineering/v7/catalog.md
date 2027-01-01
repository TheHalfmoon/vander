# R046 Signed offline guest templates

Run the full exercise from the repository root as an unprivileged user on the
pinned Ubuntu amd64 profile with Bubblewrap, user namespaces and the existing
Python cryptography package available.

```sh
VANDER_CATALOG_TEST=1 python3 -B -m unittest -v builds.test_catalog
```

Without the flag, ordinary discovery skips the guest exercise. On this WSL
Ubuntu profile, Python 3.14.4 and Node.js 22.22.1 each ran the fixed sum and
score workload. Both returned 21 after installation, 42 after upgrade and
reopening the store, and 21 after rollback. The tests also check signature
failure, unrecognized releases and packages, dependency drift, corrupt stored
code, duplicate installation, downgrade and a consumed rollback.

`builds.catalog.manifest()` generates deterministic signed metadata covering
the template versions, package hashes, launch arguments and dependency hashes.
Use `Catalog(path, PUBLIC, manifest(), SIGNATURE)` with the fixture constants
from `builds.catalog_release`. Only the trusted operator supplies the public
key and owns the database. Use `install("node", 1, "score.js")` or
`install("python3", 1, "score.py")`, then `upgrade` with version 2.
`run(runtime)` and `rollback(runtime)` each execute a fresh guest.
Call `close()` after use.

The SQLite transaction retains one previous package. It selects a new version
only after the probe succeeds. Each launch copies verified local bytes into a
private temporary tree, exposes it read-only with private namespaces, and
uses a fixed command and empty environment. The catalog accepts no uploaded
scripts, package hooks, downloads or host package directories.

The fixture key was generated in memory and discarded after signing. Any
runtime change requires reviewing the new dependency hashes and publishing a
new signature and trusted public key. The local pins record observed files,
without proving upstream origin or distribution rights. The host, Bubblewrap,
trusted application and SQLite directory remain in the trust boundary. This
exercise covers isolated Linux processes under WSL. Firecracker image assembly,
hosted authorization, production signing and key revocation remain outside
this test. No customer workloads or pilot access are enabled.
