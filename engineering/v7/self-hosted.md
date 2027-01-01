# Self-Hosted RC1 qualification

**HOLD**. Use the [pinned build](provenance.md), [private launcher](../../distribution/README.md) and [compatible rollback guide](upgrade.md). Rebuild from a clean Linux clone with complete Git history. Prepared inputs live outside Git. Never trust a package merely because its own checksum matches.

The observed x86-64 development host has about 7.6 GiB total RAM, KVM API 12 with successful VM creation, delegated CPU, memory and PIDs, SMT enabled and no delegated IO. This observation supplies no production minimum. See [qualification checks](../../runtime/qualification.py) and [jailer results](jailer.md). If admission fails check current group membership and user scope delegation, then use the read-only diagnostics before retry. Never release a held reservation manually after missing proof.

    export VANDER_CELL_ASSETS=$(realpath ../dev-assets)
    python3 -B distribution/accept_vm.py --desktop --assets "$VANDER_CELL_ASSETS"

|Steps|Exercise and limits|
|---|---|
|01â€“06|Build twice, install privately and bootstrap owner, organization, project, scoped credential and budget. Keep the owner file private.|
|07â€“11|Provision KVM, upload synthetic JSON, run summary, replay ordered events and check samples. Live output during the bounded terminal operation is checked in step 17. General command output remains post-completion.|
|12â€“16|Pause, restore and verify retained result. Fork from a paused checkpoint. Both siblings now write distinct values in the installation test. The concurrent and lost acknowledgement variants run in [the fanout suite](fanout.md).|
|17|The installed [desktop](desktop.md) runs takeover, recovery and encrypted playback in a separate bounded Firecracker session. The [terminal](terminal.md) now runs on the task VM after both siblings finish, verifies pending output before completion, reconnects by cursor, resizes and verifies the prior summary again. The standalone desktop remains a different session.|
|18â€“20|Stop and inspect signed evidence, receipt and accounting. Investigate any mismatch before restoring.|
|21â€“25|Backup drained state, restore under a rotated owner and run a fresh task. The [ledger](deletion.md) suppresses one deleted digest from a populated pre-deletion backup while preserving the other. Additional data classes remain open.|
|26â€“28|Check signed generation transitions, drift rejection and removal. Full VM schema reversal is outside compatible rollback.|

## Two actual versions

At e80546bb558b7fbbfbeb86a978404b2a077eaa11 the installation drill used the patched predecessor 7aeee8d975bfa44f435391faba7b24bd6fe267cf. Build the predecessor separately with the following command from its clean clone, using an unused private output path.

    python3 -B -c "from distribution import manage as m; m.bundle(m.tracked(),m.ROOT.parent / 'fixed.zip')"

From the candidate checkout run

    python3 -B distribution/accept_vm.py --desktop --assets "$VANDER_CELL_ASSETS" --previous ../fixed.zip --previous-digest fb771526a5e1ca2a8020f2f4f3419c69e856bda99e2c15d26319d0c700250ca5

Candidate SHA-256 1865f04061e29f3ca9ecdaa6a79fac2032322184ca58f2833f949527c1c577bc. The starting snapshot held 31 samples and 11 shadow micro-USD. Five sandboxes terminated across the initial installation, restored candidate and signed return. Both later generations returned HTTP 410 on stopped terminal output. All three transcripts were cleared and the erased credential stayed redacted. The desktop ran separately. Removal succeeded. Earlier test 58ba5e1 demonstrated legacy retention and must not be selected for return. A digest alone confers no authorization.

Without the two predecessor options the command uses a synthetic CSS variation. Local ephemeral signing, checkout bootstrap, synthetic fixtures and same-host storage do not establish independent release acceptance. Keep the deletion ledger head outside the managed cell. This evidence covers compatible data only.
