# Release decision

All eleven production gates stay on HOLD. Do not launch a public service, enable arbitrary execution or take payments. [Requirement](requirements.csv) and [order](work-orders.csv) rows identify individual owners, engineering tasks and qualification dependencies. R025, R063, R065, R067, R068 and R070 retain external prerequisites. No founder deferral is assumed.

Reproduce sporadic shutdown failures with guardian, scope and audit timestamps before broadening concurrency. Preserve quarantine on ambiguous death. Complete build rights and notice reconciliation, PostgreSQL renewal and recovery, durable accounting, guest networking, private credential delivery and integrated installation. Separate external operations, legal, payment, physical-host and customer approvals from local work.

Self-Hosted remains first. At the inherited USD 199 scenario, modeled contribution is 55.82%. BYOC at USD 299 falls from 37.48% with two support hours to âˆ’36.10% with six. At constant marginal support cost the linear break-even is about 4.04 hours. Measure actual support minutes and hosting costs before quoting margins. No customer validation or revenue is implied.

## Support limits

The [contract inputs](../../economics/cases.json) allocate USD 55 per support hour and retain 91% of gross sales before control and support costs. Under the 30% contribution target the monthly support allowance equals 60 times (0.61 times price minus control cost) divided by 55. Whole minutes round down.

|Offer|Price USD|Control USD|Target minutes|Break-even minutes|Minimum fee for 30% at modeled support|
|---|---:|---:|---:|---:|---:|
|Self-Hosted, one hour|199|15|116|181|114.76|
|BYOC, two hours|299|50|144|242|262.30|
|BYOC, six hours|299|50|144|242|622.96|

At two hours BYOC has only 24 full additional support minutes before missing the target. Prioritize Self-Hosted and measure onboarding and recovery labor by account. Maintain a separate cap on included BYOC support before considering a paid offer. Six hours at USD 299 fails even the zero-margin test. Actual workload cost and customer uptake remain unknown. Run python -B -m unittest economics.test_optimize and python -B -m economics.support.
