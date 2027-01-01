# R033 offline reconciliation review

Reviewed commit 0a4bfd6aab721c8a86de1d2ed40f86732260e156, including commercial/reconcile.py, commercial/test_reconcile.py, the guide and control/evidence.py.

## Findings

- Medium. The digest can describe data that the verifier never authenticated. In commercial/reconcile.py, authenticate returns a reference to the input dictionary. The seen mapping keeps that same reference until the final hash. I passed a generator that yielded a valid meter envelope, then changed its nested CPU value to 0 before yielding the valid sale and refund. Both runs reported matched with identical amounts but the digest differed from the unmodified batch. This affects callers reusing a buffer across yields. Snapshot the complete record before verification and use the snapshot for all later operations, including prices. Test with an iterator that overwrites a nested field after yielding.
- Low. A signed price interval with from set to 2027-02-30 escaped as ValueError. It did fail closed. Normalize malformed dates to a structured Problem for consistent handling.

## Verification

On Windows, python -B -m unittest commercial.test_reconcile commercial.test_handoff commercial.test_webhook control.test_service passed all 21 tests. The original settlement was 12 micro-USD. The corrected version retained gross 12 and settled 10. Late processor and meter deliveries returned pending until replay. Exact retries produced one credit. Different IDs for one settlement, ID reuse for another posting, cross-version signatures, an invalid allocation, changed CPU, status, amount, live mode, price ID and excluded date were rejected.

Additional in-memory probes changed the service tariff and doubled the current CPU rate after archival. The signed historical batch still returned the same result. Incorrect meter memory, storage, day, backend and unknown operation each raised MISMATCH. These probes used temporary service databases. No repository changes, KVM or PostgreSQL runs.

## Scope

The fixture pins expected usage separately from journal reads and signs test processor events locally. It demonstrates offline comparison of a trusted complete batch. It cannot prove completeness of upstream records, external processor qualification, production collection or live host metering. The archive checks held balances at creation. The new reconciliation tests do not independently exercise the mixed-ceiling reservation race or the full W05 fixture. Keep those claims separate.

## Follow-up at 7a88cdd

Both earlier findings are resolved. The verifier copies signed records before checking them. The regression test overwrites the previously yielded CPU field and obtains the same full report. Invalid tariff dates now raise Problem with TARIFF_DATE and canonical dates are required.

Ran wsl -d Ubuntu --exec env VANDER_RECOVERY_LINUX=1 python3 -B -m unittest control.test_metered commercial.test_reconcile. Four tests passed with no skips. Two supervised Linux commands used a rotated signing key. The bridge compared the checkpoint, operation, lease, deadline, sandbox, settled samples and storage snapshot. The test rejected a stale checkpoint. In an additional run I changed a stored byte count by one in the archived sample returned to the adapter using an in-memory test double. The adapter rejected it with INTERVAL_MISMATCH. The unmodified run settled one micro-USD with one processor event.

The integration test relies on two pwd commands. On faster hosts their total can round to zero, and the test would still pass without exercising the processor branch. The separate deterministic fixture covers positive settlements and corrections. For guaranteed end-to-end processor coverage, use a workload that incurs a positive charge and assert at least one processor event.

This verifies the local supervised Linux path. The supervisor measures children independently of runner CPU and memory reports, then supplies those same counters to the controller. The bridge requires a dedicated complete task log at the retained tip plus the original job rows. It detects a discrepancy between recorded and settled evidence. It cannot detect a common error in the supervisor counters. The processor remains a local fixture. No external payment, KVM or PostgreSQL qualification was performed.
