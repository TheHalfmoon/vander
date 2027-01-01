# Self-Hosted RC1 qualification

**HOLD**. Use the [pinned build](provenance.md), [private launcher](../../distribution/README.md) and [compatible rollback guide](upgrade.md). Rebuild from a clean Linux clone with complete Git history. Prepared inputs live outside Git. Never trust a package merely because its own checksum matches.

The observed x86-64 development host has about 7.6 GiB total RAM, KVM API 12 with successful VM creation, delegated CPU, memory and PIDs, SMT enabled and no delegated IO. This observation supplies no production minimum. See [qualification checks](../../runtime/qualification.py) and [jailer results](jailer.md). If admission fails check current group membership and user scope delegation, then use the read-only diagnostics before retry. Never release a held reservation manually after missing proof.

    export VANDER_CELL_ASSETS=$(realpath ../dev-assets)
    python3 -B distribution/accept_vm.py --assets "$VANDER_CELL_ASSETS"

|Steps|Exercise and limits|
|---|---|
|01–06|Build twice, install privately and bootstrap owner, organization, project, scoped credential and budget. Keep the owner file private.|
|07–11|Provision KVM, upload synthetic JSON, run summary, replay ordered events and check samples. Output during execution remains open.|
|12–16|Pause, restore and verify retained result. Fork from a paused checkpoint. Multiple simultaneous sibling writes require a separate test.|
|17|[Terminal](terminal.md) runs separately on Linux. Same-session VM interaction remains open.|
|18–20|Stop and inspect signed evidence, receipt and accounting. Investigate any mismatch before restoring.|
|21–25|Backup drained state, restore under a rotated owner and run a fresh task. Deletion across historical generations requires separate proof.|
|26–28|Check signed generation transitions, drift rejection and removal. Full VM schema reversal is outside compatible rollback.|

This matrix identifies the missing integrated steps. It does not combine different installations into one passing journey.
