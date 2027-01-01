# Independent engineering review

Internal EGM-style implementation readiness reviews. No Google participation, certification or third-party assurance. Review target [f0353d818dd3d63573eb8d65d76d0d4a904ea3d9](https://github.com/TheHalfmoon/vander/commit/f0353d818dd3d63573eb8d65d76d0d4a904ea3d9). [Replay evidence](acceptance.md).

|Panels|Severity and observation|Consequence, remedy and retest|
|---|---|---|
|A D|High at 7009892, control/operator.py provision ignored the parent of a project without tasks|Cross-organization claim. Check catalog binding, reject the second org. Closed by test_admin and reinspection.|
|B|Boundary, runtime/upstream_memory.py and lab/cell.py|Port runs at boot and restore. Six public pins replayed by integrator. Independent reviewer inspected the port and license offline. No upstream fleet scheduler or shared reservation guarantee.|
|C D F|Blocker at 7009892, control/microvm.py recover could interpret missing binding as shutdown|Unsafe release. Restrict to pre-dispatch with no samples or lease. Measured missing binding now raises SCOPE_UNVERIFIED with all 600 held. Independent offline reproduction and real journey passed.|
|E F|Major at 7009892, distribution/cell.py export lacked meter, credits and postings|Refund and storage could not be independently reconstructed. Added movements, credits, postings, archive and VM intervals. Real test verified signed data and one-unit refund. Independent synthetic case gave gross 32 and net 31. Closed.|
|G|Major open, distribution/cell.py vm_action|SQLite, external assets and forward-only recovery limit production operations. Add managed PG and independent supervision, inject activation failure and prove receipt continuity after rollback.|
|H|Major open, byoc/operator.py and enterprise/bridge.py|Local inventory and trusted claims cannot establish provisioning or MFA. Test a local provider, enrollment, sign-in, rotation, revocation and disaster recovery against an actual IdP.|
|I|Major open, clients/vander.py translate and migration/README.md|Pinned recipes cover restricted mappings. Exercise pinned upstream SDKs and compare both successful calls and unsupported-feature errors.|
|J|Minor, web/app.js language toggle|Reload lost Arabic selection. Preserve language query and section. Independent Edge replay in both directions passed. Reviewed English desktop and Arabic mobile screenshots.|
|K|Major open, engineering/v4/perf.json|Both SDK tails miss. Recomputed all six source hashes, both sets of 71 summaries and throughput independently. Test a prebuilt verified guest artifact and native asset staging with checks intact. No paid economics qualification.|
|L|Major open, engineering/v4/check.py|Original sign-off missing on 19 orders. Compared IDs, owners, criteria and fixtures to V3. Dashboard check passed. Continue using original predecessor gates.|
|M|Major local issue, distribution/accept_vm.py used one package twice and stopped at aggregate comparison|Added distinct CSS-only predecessor and actual post-restore work. Independent clean checkout passed both guest tasks with original receipt retained. Production migration remains open.|

The first independent reviewer tested a 7009892 in-memory archive, 30 passes and 4 skips. A fresh reviewer at 0bf409d ran 62 passes and 7 skips and repeated the three corrected A–F checks. The latter reviewer rechecked the f0353d8 diff and K/L evidence. A separate clean-clone reviewer executed 35 Python and 5 Node cases, Edge fixture and packaged WSL acceptance at 0bf409d, then repeated affected J and M cases and independently compared all package entries at f0353d8. Skips and duplicates are excluded from the acceptance count. These focused reviews do not satisfy the independent production security or finance gates.
