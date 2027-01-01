# W17 physical capture runner

**HOLD.** The [runner](../../qualification/run_capture.py) implements the handoff in [bench.md](../../docs/vander/bench.md). This checkout lacks the two hosted Go tests, independent lab enrollment and signed observations. No pilot, VM performance, billing or security result follows from a runner exit code. The implementation supports physical SMT-off cohorts only. Run each load separately.

From the repository root, `python -B -m unittest -v qualification.test_run_capture` exercises temporary synthetic files and keys, mocks both Go tests and invokes the real evaluator. `python -B qualification/run_capture.py` returns 2 on HOLD. Only run the latter with credentials and harnesses on an independently approved disposable host. A successful capture returns 0 for one cohort. Preserve the printed private directory even if the capture fails. Retry with a new directory and run ID.

## Lab integration

Use an operator-controlled environment, trusted checkout and toolchain, and a dedicated account without concurrent writers. Provision these variables independently of the guest.

* `VANDER_EVIDENCE_BASE` selects an existing private parent outside the checkout. The runner creates a new 0700 subdirectory.
* `VANDER_ELIGIBILITY` points to the absolute external copy of `qualification/eligibility.json`. Sign after committing the harness so the profile can identify the exact clean revision.
* `VANDER_REVIEWER_KEY` pins the raw Ed25519 reviewer public key in lowercase hex. `VANDER_DEPLOYMENT_SHA256` pins the digest of the approved profile data from deployment inventory. Never derive either pin from a submitted artifact.

Use JSON envelopes with `data` and hex `signature`. Sign the ASCII domain `vander.w17.profile.v1` or `vander.w17.sidecar.v1`, one NUL byte and [control.evidence.body](../../control/evidence.py) of the data. Hash the same canonical data without the prefix for the profile ID. Use lowercase hex SHA-256 digests.

The profile contains the [enrolled host](../../runtime/qualification.py) under `host`, Git `commit`, Unix seconds `valid_until`, `smt=false`, `reserve=4`, `concurrency` of 1 or 5, true `synthetic_only` and `isolation_approved`, a separate `observer_key` and digests for `runtime`, `template`, `seed`, `fixtures`, `deny` and `preview`. Independent review must confirm actual deployment, full host configuration, fixture provenance, network isolation and reset procedure. The local inventory covers a subset of these checks.

The Go harness receives `VANDER_RUN_ID`, `VANDER_SOURCE_SHA` and the eligibility path. After TestHostedRestore, TestCapture receives one absolute output path via `-out`. Write the exact five-field JSONL from bench.md and have the independent observer write adjacent `sidecar.json`. Keep private keys outside the harness. The signature covers the whole ordered trial array.

* Sidecar data includes `commit`, `profile` digest, `run_id`, exact JSONL byte digest `sha256` and `trials`. Require true attestations for `restore`, `revocation`, `deny`, `preview`, `zero_spend_denials`, `cap` and `isolation`.
* Each trial includes `id` as [mode, run, trial], `seed`, `cohort` equal to run ID, `status` equal to ok, true `nonce`, `safe`, `deleted`, and digests of retained `vm` and `billing` evidence. Record `attempts`, first attempt duration `first_us`, monotonic `send_us`, `echo_us`, `expiry_us`, `stop_us` on a common clock, and resource deltas `cpu_us`, `ram_mib_us`. Preserve failures. The runner conservatively holds on any failed trial before evaluating latency.

The [tests](../../qualification/test_run_capture.py) show the serialization. The observer and reviewer remain responsible for validating referenced raw evidence, including actual reset independence, recovery, stop fencing and meter accuracy. Signed declarations alone cannot establish those outcomes. All independent gates in bench.md remain open.
