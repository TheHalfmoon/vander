# R041 and R042 independent functional review

Reviewed d4b77aa3cfd9a5877908bbf9e793f94d57446c69. Keep both partial for the full requirements. Local development evidence supports the narrower claims below.

## R041

- edge/stream.py reads committed jobs and operation frames for a completed successful command. The loopback gateway in edge/gateway.py still serves a synthetic upstream. The new adapter has no public listener or live bidirectional path to the guest.
- For each pull the gateway lock and control write transaction protect the task, credential, VM identity, state, output integrity and release decision. A separate edge transaction records quota and frame audit before returning data. Revocation prevents subsequent pulls. A downstream write can still fail after charging.
- The one-use grant travels over a pipe to a fixed local Bubblewrap helper which proves receipt and exits. This exercises ephemeral delivery to that helper only. No guest secret injection, trusted ingress, or general environment and output redaction has been demonstrated. The delivery canary check covers the edge database file. It does not inspect every log, journal or guest surface.
- Cover suspension during an open stream in an integrated test. The worker and preview both consult the incident table. Existing live tests exercise credential revocation and incident suspension separately.

## R042

- control/service.py checks task admission before reads and replay. control/microvm.py stops at the next worker decision, allowing an already claimed action to finish. control/incidents.py snapshots nonterminal sessions and checks the authenticated guardian receipt plus kernel scope for bound sessions. Never-launched waivers use a separate path. Reclamation checks jobs, files, sleepers, checkpoints and the box reservation.
- Reconciliation is limited to the box. In a temporary SQLite unit fixture I seeded one terminated never-launched session, balanced reservation movements and an audited waiver. _verify returned never-launched with zero gross. Introducing one residual held unit in wallet/org left that result unchanged. Introducing the same discrepancy in box/b raised ACCOUNTING_MISMATCH. See control/incidents.py lines 92–106 and edgeprobe.log. The live test asserts healthy aggregate totals separately. For wider assurance, compare shared budgets against all contributing movements and test aggregate discrepancies before confirmation.
- Case handling is local to the ordinary development VM profile and a shared owner role. Manual classification and reinstatement do not establish external fraud escalation, independent appeals, or production operations. The guardian runs on the same trusted host.

## Evidence

Independent ordinary-user WSL run with VANDER_CELL_ASSETS unset passed 28 tests in 1.051 seconds. See edgeunits.log.

    python3 -B -W error -m unittest -v edge.test_stream.Stream edge.test_gateway edge.test_policy control.test_incidents.Scope

Reviewed the parent run in stream.log. All 14 tests passed in 32.356 seconds, including CellStream, VMGateway and both live incident tests. These suites overlap. I did not independently launch VMs or PostgreSQL. This is functional review only and supplies no production or security sign-off.
