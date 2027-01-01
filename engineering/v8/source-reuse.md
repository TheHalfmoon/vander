# R023 · Frozen runtime publication

The release remains restricted to the trusted development profile. The Ubuntu archive signature authenticates the two exact descriptor bytes through its signed index. This establishes archive publication, not personal uploader certification or freshness of a moving update channel. Kernel image and modules are linked to source names, the reviewed version and binary package digests. The [proof](../../supply/ubuntu-proof.json) also records the three matching source objects.

On the reviewed Ubuntu host, start with the [V7 cache](../v7/provenance.md). Extract Cargo.lock from the pinned Firecracker source root into that cache. Use private new output directories. Only the fetch and upstream comparison need the network.

    set -eu
    python3 -B -m supply.ubuntu_archive ../publication ../cache --fetch
    python3 -B -m supply.inventory ../cache ../dev-assets ../regenerated ../publication
    cmp ../regenerated/runtime.spdx.json supply/runtime.spdx.json
    cmp ../regenerated/notices.txt supply/notices.txt
    python3 -B -m supply.link_audit ../dev-assets ../cache --check supply/link-proof.json
    python3 -B -m supply.notice_audit --cache ../cache --upstream
    export VANDER_SOURCE_CACHE=../cache VANDER_ARCHIVE=../publication
    export VANDER_LINK_CACHE=../cache VANDER_LINK_ASSETS=../dev-assets
    python3 -B -m unittest -v supply.test_ubuntu_archive supply.test_link_audit supply.test_notice_audit distribution.test_release.Inventory
    python3 -B distribution/accept_vm.py --assets ../dev-assets

Require all 15 tests with zero skips. The final drill signs ten incomplete upgrades. Each must be refused while the original configuration remains selected. The next complete upgrade must succeed and permit an explicitly signed return. Its default predecessor is a synthetic variation. To test real versions add --previous and --previous-digest for an independently verified compatible archive.

The generator now requires the publication directory. The Ubuntu archive keyring, gpgv, GNU binutils and compiler remain host dependencies. No trust root is downloaded alongside a release. The [link report](../../supply/link-proof.json) supplements the SPDX graph. GCC linker maps reproduced all three reviewed guest image digest pins. They identify selected object members, including sections that the linker can discard. The Firecracker and jailer analysis checks debug CRCs and matching ELF build IDs. Paths identify 25 and 5 registry versions respectively. Missing paths do not prove absence. The compiler recipe points to a patched musl 1.2.5. Only an authenticated build record or matching reproducible build can settle the exact publisher sysroot and final object selection.

The [notice register](../../supply/notice-register.json) supplies six additional attribution records using the pinned registry archives and repository revisions. Preserve their original terms. The available device_tree repository revision describes 1.0.3. Its metadata cannot supply a missing notice for 1.1.0. Seek an authoritative version-specific attribution and redistribution review. Windows import archives also need separate qualification before distribution. Never derive a grant from an SPDX declaration.

The installer and upgrade validator pin both reports, the notice register and seven notice files. A missing or edited member invalidates the package. Previous releases without those records cannot be selected by this bootstrap. Preserve the old bootstrap for offline recovery and test a second compatible generation before authorizing a return. No automatic downgrade is permitted. The added audits reuse existing archive, SPDX and guest construction code. Upstream application code has not been imported into the service.

## Restore missing release inputs from Git pins

Use the [cache builder](source_cache.py) in a trusted Linux checkout. Point it at a private local filesystem that supports hard links. The command stages missing objects, verifies digests before creating their final names and refuses a changed existing object. No downloaded code is run. This verifies source bytes and archive membership. Exact publisher link inputs remain open.

    python3 -B engineering/v8/source_cache.py ../cache --fetch
    python3 -B -m supply.ubuntu_archive ../publication ../cache --fetch
    python3 -B engineering/v8/source_cache.py ../cache --publication ../publication
    python3 -B -m migration.sdk_check ../sdk7 --fetch
    python3 -B -m unittest engineering.v8.test_source_cache

An unprivileged WSL check verified the 197 registry archives, Cargo.lock derived from the pinned source, Firecracker release and five source inputs. The three Ubuntu source members matched the independently verified signed publication. A selective refill exercised a missing linux-signed.dsc from the frozen snapshot, a missing device_tree-1.1.0.crate and regeneration of Cargo.lock. Other inputs came from already pinned bytes. Five tests cover wrong data, bounds, symlinks, existing conflicts, publication races and reuse. Follow the [guest acquisition steps](../v7/provenance.md) separately.
