# R046 · Signed offline templates on a development microVM

The [runner](../../lab/node_guest.py) takes a consistent snapshot of two installed templates from the [catalog](../../builds/catalog.py). It verifies the existing detached fixture signature, the exact package bytes for each active version and all runtime dependency hashes. No package path, arguments or executable originate from the database. The two scores describe that snapshot even if a concurrent upgrade subsequently commits. A trusted operator controls the database, checkout and host tools.

The runner assembles an ephemeral newc archive and requires its complete digest to match one of four development pins for the active version pair. These pins include the [guest init](../../lab/node_init.c), compiled with the fixed signed argument vectors. They supplement the existing catalog signature. They provide no external build attestation. The original default initrd and admission gates are unchanged. The guest has no network, disk, vsock, shell or caller-supplied command. PID 1 starts each interpreter sequentially under UID and GID 65534, with no supplementary groups, no new privileges and an empty environment. It checks child status and output. The host checks the expected ordered results and fresh boot nonce, then reaps Firecracker and removes the staging directory.

## Reproduce

Use an ordinary Ubuntu x86-64 Linux user, the pinned Firecracker development assets, KVM, Bubblewrap, GCC with static linking, GNU cpio and systemd user delegation. The measured checkout used Ubuntu GCC 15.2.0-16ubuntu1, GNU cpio 2.15, /usr/bin/node 22.22.1 and /usr/bin/python3 3.14.4. Host runtime updates or toolchain drift can invalidate pins. Review the complete build before changing any digest. Use a private local machine with at least 2 GiB free RAM and 768 MiB free in /tmp.

```sh
export VANDER_CELL_ASSETS=/absolute/path/to/verified/assets
VANDER_NODE_GUEST=1 VANDER_CATALOG_TEST=1 python3 -B -m unittest -v lab.test_node_guest builds.test_catalog
systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s \
  python3 -B -m lab.node_guest "$VANDER_CELL_ASSETS" --drill
```

Replace the final --drill argument with the path to a trusted catalog SQLite file containing both installed runtimes for a single read-only execution. The drill runs the existing catalog's Bubblewrap preflight on install, upgrade and rollback. Each transition is followed by a new Firecracker VM. A damaged active payload must fail selection before the next VM can start.

## Evidence and limits

Seven tests passed without skips on ordinary Ubuntu WSL2, including all four image combinations, rollback and invalid package and signature cases. A separate three-boot run produced the following observations.

| Action | Node and Python scores | Start through both results, µs | VMM CPU, µs | Scope peak, bytes |
|---|---|---:|---:|---:|
| Install | 21 and 21 | 6,398,141 | 6,400,180 | 379,813,888 |
| Upgrade | 42 and 42 | 1,440,055 | 1,436,033 | 380,268,544 |
| Rollback | 21 and 21 | 1,344,208 | 1,339,541 | 380,284,928 |

The installation and rollback images matched SHA-256 e804b568b2659e811f5e9a203b574bfcae3b2d66250e19ca5633a8d1f818a348. Each run used one vCPU and 512 MiB guest RAM under the 1 GiB development leaf. The peak is cumulative across the three launches. Start excludes image construction and package preflight. CPU includes teardown. All three VMMs were reaped after intentional termination with zero remaining tasks. These timings are individual observations and establish no latency percentile or commercial cost.

The auxiliary runner qualifies a fixed trusted calculation only. The catalog key is a fixture. Runtime redistribution, general package signing, hostile workload isolation and production launch remain on hold. This runner alone establishes no console, SDK or MCP integration. No runtime binaries or generated images are distributed.

## Operator routes

Set VANDER_CELL_ASSETS and run from the trusted checkout using a private directory. The console is a command-line interface. Use the same database for each operation.

    python3 -B -m clients.catalog_guest /private/path/db install node 1
    python3 -B -m clients.catalog_guest /private/path/db install python3 1
    python3 -B -m clients.catalog_guest /private/path/db run
    python3 -B -m clients.catalog_guest /private/path/db upgrade node 2
    python3 -B -m clients.catalog_guest /private/path/db rollback node
    python3 -B -m clients.catalog_guest /private/path/db mcp

The Python SDK is clients.catalog_guest.GuestCatalog(assets,database) with change(action,runtime,version) and run(). Install and changes use a local isolated probe. Run starts a separate VM from the verified pair. The private stdio MCP server accepts initialize, tools/list and tools/call for catalog_score without arguments. It allows three run attempts per process, with no mutation tool. The trusted operator controls the database, assets and process lifetime. This does not implement hosted browser-console access or SDK language parity.

    VANDER_NODE_GUEST=1 VANDER_CATALOG_TEST=1 python3 -B -m unittest -v lab.test_node_guest builds.test_catalog clients.test_catalog_guest

The eight cases passed on Ubuntu WSL2 in 31.492 seconds, including the command-line, Python and stdio routes.
