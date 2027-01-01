# Independent review of D, E, I, J, M, N and O

Tested e906ec8b88458a4abd714fca00205f56dbbe2c92 in a fresh single-branch GitHub clone of TheHalfmoon/vander, branch codex/vander-v6-engineering-closure, with core.autocrlf disabled and detached HEAD. The lab supplied existing trusted assets. No release or isolation certification is implied.

## Findings

- Major for a latency claim. engineering/v6/performance.md lines 11–25 and engineering/v6/bench-*.json. Pooling create_ready_us by mode with nearest rank gives 1,200 ms prepared and 1,347 ms staged p95. Both miss 1,000 ms. The 6 ms warm p95 consumes an existing reservation. Keep the target open and repeat the five cohorts after performance changes.
- Nit for historical reporting. engineering/v6/performance.md lines 38–42. Compare each report's source mapping to SHA-256 of the checkout. All ten differ for control/microvm.py, lab/cell.py and clients/vander.py. Eight also differ for engineering/v6/bench.py as expected from pre-staging changes. Retain the 52 trials as historical measurements. Publish the measured trees or rerun on a tagged revision for exact replay. This review recalculated readiness from the samples and did not rerun the benchmark.

## Reproduction and results

Run from the detached checkout with Ubuntu WSL, KVM, an authorized development asset directory and Windows Edge with Playwright.

- wsl -d Ubuntu --exec python3 -B distribution/accept_vm.py --assets ../dev-assets passed. Package SHA-256 ff7fb8c7c8aba26a14065fd313e5a939908f8706c454d192e2249364d802b27b. Actual guest, fork, restore, signed return and removal succeeded with 16 samples, 14 net units and three terminated sandboxes. The predecessor was a CSS fixture.
- Under Ubuntu, python3 -B -m unittest edge.test_gateway edge.test_policy interactive.test_desktop distribution.test_release distribution.test_cell ran 29 tests with two desktop skips. VANDER_XVFB_TEST=1 python3 -B -m unittest interactive.test_desktop interactive.test_session then passed all ten. VANDER_CELL_ASSETS=../dev-assets python3 -B -m unittest edge.test_vm_gateway passed connected revocation. The preview uses loopback and a synthetic payload. Xvfb runs a fixed panel.
- On Windows, python -B -m research.v6_sources verified all six public source pins. python -B web/check_overview.py and python -B web/cross_vm.py --assets ../dev-assets passed the bilingual fixture and live guest journeys.
