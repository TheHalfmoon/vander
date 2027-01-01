# Independent review of R046

Reviewed builds/catalog.py, catalog_pins.py, catalog_release.py, test_catalog.py and engineering/v7/catalog.md. The reviewed synthetic manifest SHA-256 was 5bb5aa6031245e51e669389716b5d184f32adce53697e849523eff5c75a84795.

All three tests passed under unprivileged Ubuntu WSL with VANDER_CATALOG_TEST=1 python3 -B -m unittest -v builds.test_catalog. The actual Bubblewrap guests ran signed Python and Node.js fixture packages. Each returned 21 after installation, 42 after upgrading and reopening, and 21 after rollback. Negative cases cover invalid signatures, unsupported releases or packages, dependency drift and changed payloads.

Additional independent probes for each runtime forced the upgrade subprocess to time out and verified the prior version still ran with result 21. Corrupting the saved rollback payload caused rollback rejection and the active version still returned 42.

The application verifies the detached signature and checks the exact manifest, including 31 Node and 29 Python dependency entries. The runtime stages the same bytes it checks before launch. No blocking issue found for this fixed local fixture. The operator controls the verification key and database. Upstream provenance, production signing, remote authorization and VM qualification remain outside this evidence.
