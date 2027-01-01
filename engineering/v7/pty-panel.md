# Independent R045 and installed journey review

Reviewed 7bff042 through 58ba5e11d1f9b7d6b32bc5f73aeb68896df93144 after panels A, B and C. Retain C for R045 and W09. Hold full RC1. I launched no guest and used no network. The guest and Edge results below are supplied run evidence. The release8.log run was still advancing through tests when reviewed. I give no final release verdict from that log.

## Scoped passes

The earlier objections about streaming and terminal interaction in section 14 steps 10 and 17 are resolved for the installed trusted development fixture. distribution/accept_vm.py lines 151-166 opens on the resumed parent, checks the first frame while pending, reconnects after sequence one, checks resize, calculations, quit, exit and retained summary. This occurs after the fork exercise. The separate desktop check contributes no evidence to this determination. vmtty8.log reports test_guest_tty passed and installed package 174b678913e646d17250de0cdb552dd6cc69c9a15579c923fbc4d2c759b8d18b with guest_pty true, 31 samples, 18 net units, four terminated sandboxes, restore and removal. web8b.log reports Edge replay, resize, calculator, Arabic cancellation, timeout and release.

control/microvm.py restricts capability to ordinary MicroVM. control/terminal.py checks scope and actor. control/guest_terminal.py rechecks the lease, owner and job credential and serializes bounded delivery. lab/cell.py and lab/payload.py validate fixed vsock messages. lab/guest.c lines 80-174 uses actual devpts descriptors, guest window ioctls and bidirectional reads and writes in PID 1. This qualifies the fixed calculator only. Keep the existing profile limits. I independently ran python -B -m unittest -v lab.test_payload, nine passed. I recomputed SHA-256 for all 14 distribution/manage.py ORIGINS entries, all matched. This verifies local pins only.

## Major R045 and W09. Output survives sandbox termination

control/microvm.py lines 342-346 seal deletes files and marks TERMINATED but retains terminal frames. Reconciliation at lines 300-303 prunes only after deadline plus retention. control/service.py lines 205-216 checks the submitting credential and presence of frames. engineering/v7/terminal.md promises immediate 410 after termination. On Windows I extracted the unchanged seal method with Python AST to avoid the Linux fcntl import, loaded control/schema.sql in memory, seeded a ready box and succeeded terminal job, called seal then Service.read as the same actor. The terminated box returned frame 1, tty ready. This is a database and service reproduction. No cross-actor access was observed. web/check_terminal.py lines 127-129 intercepts the request and supplies 410.

Clear terminal frames atomically in seal. Preserve operation status and billing. Add real post-stop event reads for the original credential, require HTTP 410, verify status and receipt remain readable and exercise recovery sealing. Repeat the installed and browser tests without injecting that response.

## Major R045. Applicable client coverage remains incomplete

engineering/v7/terminal.py lines 20-66 exercises CLI, Python, TypeScript and MCP against linux-dev and expects closed. Firecracker emits bye. The VM and Edge evidence does not establish the remaining clients on that backend or original W09 error parity. Run the four-client fixture on the supported Firecracker development profile with its actual template, deadlines and frame expectations. Require exact retry, resume, terminal exit, cancel, timeout 124, revoked access denial, real expired cursor mapping and final reconciliation.

## Blocker for independent RC1

The preceding panel finding stands. distribution/accept_vm.py uses checkout bootstrap files and lines 48-56 manufacture the predecessor by editing CSS and signing locally. Repeat all 28 steps on an independent host without the checkout, with authenticated bootstrap, assets and two actual signed versions. Retest deletion preservation beyond credential redaction and the restored task, upgrade, rollback and removal. No production or redistribution qualification follows from this review.
