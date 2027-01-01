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
