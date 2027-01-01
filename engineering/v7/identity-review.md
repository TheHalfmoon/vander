# R029 independent implementation readiness review

R029 decision B — Engineering complete at 4b157f287945936d3190dd1b57c2572dd7025e08. Managed external provider qualification remains pending. The supported interface is the trusted adapter documented in engineering/v7/identity.md. Reviewed the committed packaging and startup changes. No open blocker or major finding in this scope.

**Major, resolved.** control/__main__.py lines 41–48 formerly checked enrollment before control/evidence.py opened a second transaction for statement export. A flagless replica could read after enrollment committed. Verified control/evidence.py lines 14–20 now check hosted status and signing availability under the transaction that reads the task.

**Enrollment and scope.** enterprise/pg_identity.py lines 13–36 and control/migrations/004_identity.sql install a pinned policy and revoke existing access atomically. control/owners.py lines 10–43 and 85–102, control/team.py lines 7–26 and control/service.py lines 103–164 enforce enrollment, role, task and member boundaries. Hosted owner idempotency includes the subject. engineering/v7/identity.py lines 89–126 checks wrong task, demotion, observer denial, replacement identity and cross-owner deletion.

**Disable and issuance.** enterprise/oidc.py lines 104–140 validates nonce, issuer, audience, MFA and time before hosted minting in the same transaction. enterprise/pg_identity.py lines 61–146 and control/store.py lines 95–108 serialize issuance and offboarding. engineering/v7/identity.py lines 127–164 observes an advisory lock waiter and checks revocation on both replicas and denial of pending login.

Windows verification ran python -B -m unittest enterprise.test_bridge enterprise.test_oidc enterprise.test_provider control.test_team control.test_service control.test_wire control.test_operator. All 41 passed on rerun. The first broad run had a CLI interruption and missing MCP id in control.test_wire.Transport.test_lost_ack_and_stream_deadline. See the timer follow-up below. I inspected the PG18 drill code and the supplied idpg.log. It records successful enrollment and downgrade denial, two-controller revocation and rollback, R027 scoped claims and previous-reader carryover, and ten further PostgreSQL tests. I did not execute those PG18 drills personally.

## R028 timer follow-up

Decision A — Accept the local transport delta at c55fb0116eb382d64a1a0500e82884571e93a925. The two-commit diff from 919671a passed git diff --check.

**Major, resolved.** clients/vander.py lines 76–85 and 126–130 now recheck the monotonic deadline after every early wake before shutting down the socket. clients/test_clients.py lines 166–174 forces two early readings and checks a single shutdown. This addresses the premature disconnect path. The exact cause of the earlier MCP failure was not independently isolated.

The supplied timer.log records 19 passing tests and five consecutive passing live transport reruns. My additional Windows rerun passed 15 tests via python -B -m unittest discover -s clients -p test_clients.py and the live control.test_wire.Transport.test_lost_ack_and_stream_deadline case. These results cover the local transport scope only.
