# Self-hosted release hold

[The source and installer evidence](source-reuse.md) covers rejection of missing prerequisites. [The previous acceptance](../v7/self-hosted.md) does not qualify the new revision. Rebuild a distinct earlier compatible package, verify its digest, and run distribution/accept_vm.py with --assets, --desktop, --previous and --previous-digest in a clean Linux checkout. Keep the opt-in development runtime private. A complete integrated 31-step journey and independent release decision are outstanding.

## Distinct revision trial

The initial restored server returned HTTP 503 INVALID_RESPONSE on statement export. The closed Firecracker response schema omitted signed vm_bindings. Added strict sandbox keys, epochs and boot IDs and negative tests for the runtime matcher and Draft 2020-12 validator. All 11 wire tests passed. On WSL2 a package built from c9cef953fa89ab17ff006e4e5c3997290300ecc6 with SHA-256 11d8927b43a4bf0458418c4dd14a37fc7861cd1e8fefbdaeb44bdd0f626f90e1 upgraded to 63f51dab6a4e9e6baad53dbae8fe44568d8f072b81ba66c383d847ceb8e72cc5. The desktop drill rejected ten omissions, restored the backup, exercised guest PTY and signed return, and removed the temporary deployment. Five terminated guests, 33 samples and 12 micro-USD net. This is a development package observation. Repeat after changes to packaged files.
