# Self-Hosted RC1 qualification

**HOLD**. Use the [pinned build](provenance.md), [private launcher](../../distribution/README.md) and [compatible rollback guide](upgrade.md). Rebuild from a clean Linux clone with complete Git history. Prepared inputs live outside Git. Never trust a package merely because its own checksum matches.

The observed x86-64 development host has about 7.6 GiB total RAM, KVM API 12 with successful VM creation, delegated CPU, memory and PIDs, SMT enabled and no delegated IO. This observation supplies no production minimum. See [qualification checks](../../runtime/qualification.py) and [jailer results](jailer.md). If admission fails check current group membership and user scope delegation, then use the read-only diagnostics before retry. Never release a held reservation manually after missing proof.

    export VANDER_CELL_ASSETS=$(realpath ../dev-assets)
    python3 -B distribution/accept_vm.py --desktop --assets "$VANDER_CELL_ASSETS"

|Steps|Exercise and limits|
|---|---|
|01–06|Build twice, install privately and bootstrap owner, organization, project, scoped credential and budget. Keep the owner file private.|
|07–11|Provision KVM, upload synthetic JSON, run summary, replay ordered events and check samples. Live output during the bounded terminal operation is checked in step 17. General command output remains post-completion.|
|12–16|Pause, restore and verify retained result. Fork from a paused checkpoint. Both siblings now write distinct values in the installation test. The concurrent and lost acknowledgement variants run in [the fanout suite](fanout.md).|
|17|The installed [desktop](desktop.md) runs takeover, recovery and encrypted playback in a separate bounded Firecracker session. The [terminal](terminal.md) now runs on the task VM after both siblings finish, verifies pending output before completion, reconnects by cursor, resizes and verifies the prior summary again. The standalone desktop remains a different session.|
|18–20|Stop and inspect signed evidence, receipt and accounting. Investigate any mismatch before restoring.|
|21–25|Backup drained state, restore under a rotated owner and run a fresh task. The [ledger](deletion.md) suppresses one deleted digest from a populated pre-deletion backup while preserving the other. Additional data classes remain open.|
|26–28|Check signed generation transitions, drift rejection and removal. Full VM schema reversal is outside compatible rollback.|

The optional desktop drill requires the dependencies in desktop.md. It runs from a separately verified extraction of the installation archive with bounded delegation. The rehearsal 7ac00a5abc107d1f52dd6fd9de04d00bd4824ba4d9105df4d0b14a5768aabe6a passed with 26 samples, 18 micro-USD before recovery, four terminated sandboxes and confirmed signed return and removal. Preserve the private ledger head outside the managed cell.

This matrix identifies the missing integrated steps. It does not combine different installations into one passing journey.
