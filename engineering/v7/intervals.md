# Linux development usage journal

The opt-in supervisor in [witness.md](witness.md) records one closed usage
interval per completed worker command before the controller attempts settlement.
Use one dedicated, fresh supervisor process for each claim. The supervisor
reads Linux RUSAGE_CHILDREN after reaping the runner and adopted children,
times the launch with a monotonic clock, counts the UTF-8 bytes of the
input files and records the boot ID. The worker supplies the command exit
code. CPU includes runner overhead. Peak RSS is the largest child RSS
reported by Linux. Multiplying that peak by elapsed time estimates memory
use. File bytes describe a snapshot at dispatch. This path lacks continuous
storage metering, aggregate memory sampling and independent host attestation.

## Operator setup

1. Use a private directory on a durable local filesystem under trusted
   supervisor custody. Keep both the journal and its sibling `.head` file
   outside worker mounts. Keep the directory and the key inaccessible to
   workloads. Use the trusted allowlisted runner described in the witness
   guide. Same-account arbitrary code and compromised hosts are excluded.
2. Generate an Ed25519 key with `Ed25519PrivateKey.generate()` from
   `cryptography`. Dedicate it to one journal. Store it in the operator's
   secret store separately from the termination key. Provision once using
   `root = control.intervals.create(path, key)`. Pin the returned raw
   public bytes in verifier configuration. Keep the initial checkpoint
   from `recover(path, root)` separately. If provisioning fails, inspect
   both files before retrying at a fresh path.
3. Add a `meter` object to the supervisor's private input pipe. Its
   `path` is the absolute journal filename, `root` is the pinned raw public
   key in hex and `key` is the active raw private key in hex. Never echo the
   pipe or put keys on the command line. Without this profile the previous
   development runner accounting path remains in use.
4. Retain each returned `checkpoint` (sequence and SHA-256 digest) with
   the trusted operator independent of the journal. Serialize updates by
   sequence. Preserve the highest sequence when responses arrive out of
   order and investigate conflicting tips at the same sequence. Quiesce
   writers before verifying a snapshot against its exact retained tip.

## Journal rules

Each canonical JSON event binds its sequence, previous digest, observation
time, event kind and data. The first digest commits to the pinned public
key. Ed25519 signs the domain-separated payload. Each following digest
commits to the payload and signature. Usage data includes the operation,
task, box, lease and deadline. Duplicate operations and leases, overlapping
intervals on one box, regressing observation times, and records submitted
at or after lease expiry fail validation. UTC elapsed time must agree with
monotonic duration within 5 ms. A committed interval remains verifiable
after expiry. Verification confers no authority to extend a grant.

SQLite serializes appends with BEGIN IMMEDIATE. Both file-backed databases
use DELETE rollback journals, synchronous EXTRA and one attached-database
transaction. Keep the pair on the same local filesystem with functioning
locking and sync support. Preserve SQLite recovery files after a crash.
Verification replays the complete chain and compares the result with both
the local anchor and supplied checkpoint. Key changes consume sequence
numbers. Only usage records appear in the returned list. A full scan per
append limits this implementation to small local runs.

## Rotation and interruption

Drain dispatches. Save the current checkpoint, verify the journal and
provision a fresh private key. Call `rotate(path, root, active, new)`.
The active signer authorizes the change and the new signer proves possession
against the current tip. Record the returned checkpoint, verify with the
original root, then switch the private input and retire the old secret.
Reactivation of an earlier key is rejected. On suspected compromise freeze
dispatch, retain the last independently verified history and provision a
new journal and root after investigation. Rotation depends on trust in the
outgoing key.

After an interrupted append or lost response, drain writers and use
`recover(path, root)` with the trusted local anchor. Compare the result
with separately retained checkpoints before adopting a later tip. Resolve
discrepancies against operator records. Restoring both files together can
roll back local recovery. An independent latest checkpoint detects this
when supplied to `verify(path, root, checkpoint)`. Stop on any missing
file, signature failure, sequence gap, rollback or conflicting checkpoint.
Never recreate the anchor from the usage file.

The controller's settlement transaction is separate. Compare verified
operations with the controller's settled samples and receipts by exact
operation ID. A crash before append can leave a fenced launch without a
sample. A crash after append can leave a signed interval without settlement.
Preserve the hold and follow the witness procedure for uncertain launches.
Investigate missing and unmatched records without retrying the workload
or authorizing another debit. The usage journal cannot prove termination.

Run `python -B -m unittest -v control.test_intervals` to exercise local
recovery, concurrent duplicate submission, rotation and tamper rejection.
The subprocess tests exit immediately before and after a transaction commits.
Physical power loss and storage hardware durability remain unqualified.
