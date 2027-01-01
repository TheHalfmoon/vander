# Engineering changes since V6

Use [closure.csv](closure.csv) for the exact per-requirement implementation, acceptance criteria, tests and review links. The [order register](work-orders.csv) tracks end-to-end decisions separately. Partial status survives an implementation commit until its remaining obligations have evidence.

|Boundary|Change in the product|Operator consequence|
|---|---|---|
|[Dispatch](pg.md)|Restricted PG18 login claims a project-bound lease. A separate [supervisor](witness.md) witnesses process death.|A missing stop receipt leaves funds reserved. Preserve both controller and witness evidence.|
|[Wire](wire.md)|The service validates versioned traffic and returns a live schema across four clients.|Use the same idempotency key after a lost response. Resume streams at the last accepted cursor.|
|[Identity](identity.md)|Enrollment, signed updates and revocation run through PG18 transactions.|Pin the provider and administrative key. Use a fresh tenant for qualification.|
|[Supply](provenance.md) and [upgrade](upgrade.md)|The bootstrap verifies source pins. Compatible local generations can reverse schema versions without losing later audit rows.|Inspect local migration telemetry after interruption. No blanket VM downgrade.|
|[Runtime](runtime.md)|A guardian outside the delegated scope verifies shutdown. [Persistent sleep](sleep.md) uses a separate opt-in profile.|Store the controller, fencing evidence and key registry under separate recovery policies.|
|[Native decision](native/README.md)|Keep the current service after ledger trials and the [concurrency matrix](native/matrix/README.md).|No new native helper or ABI in distribution.|
|[Spending](grants.md)|Bounded SQLite grants check every ancestor, authenticate renewal and publish audit events transactionally.|Reconcile a failed grant before releasing funds. No collection.|
|[Reconciliation](reconciliation.md)|Signed source batches match archived settlements and corrections. An [independent Linux supervisor](intervals.md) signs usage intervals.|Preserve the latest independent checkpoint and compare close-of-task records before accepting a batch.|
|[Isolation](jailer.md) and [network](network.md)|Read back delegated limits. Test DNS and TCP policy on fixed fixtures.|Keep production held until jailer, IO, physical profile and guest NIC qualify.|
|[Preview](stream.md) and [incident handling](incidents.md)|Authorize each frame and reconcile stop proof against all budget scopes.|Use a separate escalation path for fraud and appeals.|
|[Terminal](terminal.md), [console](console.md) and [templates](catalog.md)|Interactive calculator, streamed output and verified synthetic offline templates.|The console advertises the interactive option only when the built-in worker permits it.|
|[Payment](payment.md)|Versioned consent binds test orders and disputed balances.|Reconcile independent statements. Never treat shadow debits as receipts from a real processor.|
|[Recording](recording.md) and [desktop](desktop.md)|Persist consented clips. Recover a controlled guest panel once.|Rotate viewer authority and preserve the recording lockout.|
|[Fork](fanout.md) and [volumes](volumes.md)|Reserve independent branches and apply counter updates exactly once per operation key.|Keep manifests and storage under trusted custody.|
|[Placement](placement.md) and [deployment](deploy.md)|Rotate queued tenants, maintain a spare and require signed boot-specific confirmations.|Actual host deployment and independently witnessed stops are outside this local drill.|
|[Provider](provider.md) and [deletion](deletion.md)|Validate offline plans and replay revoked credential tombstones before publishing a restored cell.|Store the current deletion anchor separately.|
|[Patch](patches.md), [capture](capture.md) and [admission](capabilities.md)|Check exact host membership, eligibility and supported CPU profiles.|An incomplete or unqualified profile stays on hold.|
|[Compatibility](compatibility.md)|Run pinned generated clients with a restricted bridge to a live simulation or Firecracker service.|Publish the translation matrix before inviting migration.|
