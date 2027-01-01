# Self-hosted release hold

[The source and installer evidence](source-reuse.md) covers rejection of missing prerequisites. [The previous acceptance](../v7/self-hosted.md) does not qualify the new revision. Rebuild a distinct earlier compatible package, verify its digest, and run distribution/accept_vm.py with --assets, --desktop, --previous and --previous-digest in a clean Linux checkout. Keep the opt-in development runtime private. A complete integrated 31-step journey and independent release decision are outstanding.

## Distinct revision trial

The initial restored server returned HTTP 503 INVALID_RESPONSE on statement export. The closed Firecracker response schema omitted signed vm_bindings. Added strict sandbox keys, epochs and boot IDs and negative tests for the runtime matcher and Draft 2020-12 validator. All 11 wire tests passed. On WSL2 a package built from c9cef953fa89ab17ff006e4e5c3997290300ecc6 with SHA-256 11d8927b43a4bf0458418c4dd14a37fc7861cd1e8fefbdaeb44bdd0f626f90e1 upgraded to 63f51dab6a4e9e6baad53dbae8fe44568d8f072b81ba66c383d847ceb8e72cc5. The desktop drill rejected ten omissions, restored the backup, exercised guest PTY and signed return, and removed the temporary deployment. Five terminated guests, 33 samples and 12 micro-USD net. This is a development package observation. Repeat after changes to packaged files.

## Shared installed session

Use Python 3.14, Node 24, the development [runtime](runtime.md), Edge and Windows Python with the Playwright package accessible through WSL interop. Only run with trusted local binaries and synthetic data. Build the two packages from a full repository checkout with the [inventory tool](packages.py). Set VANDER_CELL_ASSETS, VANDER_SOURCE_CACHE, VANDER_ARCHIVE and VANDER_SDK_CACHE to verified absolute directories. The archive path names the Ubuntu signed publication. VANDER_EDGE_PYTHON is the absolute WSL path of the Windows Python executable. Missing browser support makes the shared journey incomplete.

    python3 -B engineering/v8/packages.py --export ../private-pair
    export VANDER_FLEET_PREVIOUS="$(realpath ../private-pair/previous.zip)"
    python3 -B engineering/v8/qualify.py ../development-result.json

The [full inventory](packages.json) binds all 334 predecessor and 368 current members. Both ZIP files rebuild entirely from Git history. Separately staged guest assets, SDK archives, system tools, trust anchors and dependency caches remain necessary to execute. Use [the source recipe](source-reuse.md) and [SDK setup](compatibility.md). These fixture keys do not authorize redistribution or production.

[Installed drill](../../distribution/accept_vm.py) coverage by requested action follows. One invocation spans two data homes and three signed selections. Distinguish the installed services from the supplemental guest probes.

| Steps | What was checked | Remaining limit |
|---|---|---|
| 01–06 | Signed setup, repeat rejection, owner setup and rotation, team, project, task, scoped key and caps | Locally provisioned identity and SQLite |
| 07–09 | Real guest, SDK data.json upload and Python summary. Node client checks the same ID, READY state and file | Fixed workload |
| 10 | Installed catalog boots signed Python and Node trials with scores 21, 42, 21 | Separate guest outside the task ledger |
| 11–13 | Live guest PTY, event before completion, resize, inputs, exit and CPU samples | Restricted command |
| 14–16 | Idle pause after eight seconds on restored installation, automatic last-result wake, explicit pause and resume | No host failover |
| 17–18 | Two children inherit sequence one, write different input and preserve separate state from parent | Fork on the initial package |
| 19 | Windows Edge connects with the same scoped key, checks live sandbox in English and reads terminated receipt in Arabic. Python and TypeScript compare the same receipt on initial and restored service | Operator browser. Hosted browsing requires separate proof |
| 20 | Installed private X11 guest drill on the initial package | Separate desktop guest and identity |
| 21–23 | Five terminated sandboxes, no remaining hold, signed statement recomputed against receipts | Shadow currency only |
| 24–28 | Backup, erase one credential digest, restore with external deletion head, compare all digests, rotate owner, run again | Limited deletion domain and local witness |
| 29–31 | Upgrade before restoring the backup, signed return with a higher sequence, new command, history checks and uninstall | Controlled restart, no rolling production traffic |

The signing key is removed before operating the homes. A signed package with bootstrap drift and ten signed omissions must fail. The installed client receives synthetic credentials via a private pipe. No raw browser recordings or console credentials belong in the report.

An independent archive run at 29edf91 rebuilt c8c619cb88833443a52e2d5f926e804c32dbfa71ec5d5456eddab3cde5e74226 and passed the shared journey with 37 samples and 14 shadow micro-USD. The principal observed 43 samples and 19 on another run. Timing and shadow usage vary. Later 7db6af1 changed only control/recovery.py within the package. See [current run](acceptance.md). Full RC1 remains open.
