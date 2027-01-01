# Release decisions

Every gate is HOLD. Approval cannot close missing code.

| Gate | Evidence still required |
|---|---|
| Engineering completeness | Resolve [21 partial rows](closure.csv) and dependent work orders |
| Functional completeness | Integrated identity, execution, storage and billing across all surfaces |
| Runtime qualification | Physical isolation, privileged guardian, I/O, bounded fencing and recovery |
| Security qualification | Trusted host enrollment, independent keys and clocks, data controls, component rights and sign-off |
| Performance qualification | Prepared p95 below 1000 ms and restore below 500 ms under sustained representative load |
| Economic viability | Reconciled costs, supplier terms and margin after support |
| Self-hosted readiness | [All 31 actions](self-hosted.md) in one deployment with comprehensive deletion and recovery |
| BYOC readiness | Real provider IAM, persistent host lifecycle, offboarding and independent checkpoint storage |
| Enterprise readiness | Qualified SSO, independent backups, organization erasure and audit |
| Customer pilot readiness | Incident response, validated demand and explicit approval after qualification |
| Commercial launch readiness | Funding authority, unit economics, legal clearance, availability and founder approval |

## Continuation review

1. All 21 were processed. Every [decision](closure.csv) remains C with implementation SHA, scoped review, tests and external dependency.
2. The remaining field identifies open engineering. Major gaps include worker-loss recovery, multi-epoch billing, automated key custody, the guardian, guest transport and full provider adapters.
3. The [implementation map](implementation.md) identifies disconnected components, including language templates, desktop, split custody and PG grants.
4. Needed integration tests include R037 pressure, R042 convergence, R049 interrupted erasure, R051–54 storage and observer loss, R055 lost publication and R056 multi-store restoration.
5. No more [work orders](work-orders.csv) pass all dependencies.
6. Additional development runtime checks are possible. WSL cannot validate physical host isolation.
7. Payment transport, external custody, identity and placement fixtures remain. Provider activation and customer deployments were excluded.
8. Reuse verified archives and SDKs through the [source path](source-reuse.md). Replacements still need equivalent evidence.
9. [Review](review.md) led to schema, settlement, authorization, receipt, replay and sample coverage corrections.
10. Unmeasured worker loss, uncertain termination under load and clock authority remain reliability risks.
11. The installed clients now share sandbox and receipt identity. [RC1](self-hosted.md) still spans separate guest lifecycles.
12. The worker-loss test proves quarantine. Reconciliation from separate measurement evidence remains open.
13. More software work can proceed without spending. No paid activation occurred.
14. Independent qualification can begin with [the collector](qualify.py) and [host prerequisites](jailer.md).
15. Further work on the existing scope remains material. A new version label is unnecessary.
16. See [resume](resume.md) for the next executable experiment.

Windows automatic approval review rejected recursive removal of the exact authorized V7 directory as blocked by policy. Three GitHub-matching clean copies were verified, 4,742 files and 471,995,390 logical bytes. No V7 storage reclaimed. No bypass attempted. Current-run cleanup is reported after remote verification.
