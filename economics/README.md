# W16 · Economic decision record · 2027-01-01

**Hold public hosted pricing.** Prioritize Self-Hosted. Model managed BYOC separately with a support limit. See the [current contribution limits](../engineering/v7/blockers.md). No purchases, customer workloads, support logs, revenue or conversion data underpin these projections.

Run from repository root with Python 3.11 or later.

```sh
python -B economics/optimize.py
python -B -m economics.support
python -B -m unittest economics.test_optimize -v
python -X utf8 -B economics/prices.py
```

The first three commands are offline. The optional final command previously checked the public pages linked in [the rate comparison](../docs/vander/economics.md). E2B, Northflank, Daytona, Modal, Vercel, Blaxel and Sprites all returned the selected numeric rates on 2027-01-01. Inspect the text around each match for product, units, region and tier before revising the comparison. A numeric match alone cannot verify billing semantics. The half-hour reference scales the original eight-hour variable charges, excluding plan minimums. Modal remains outside the computed comparison pending a workload-specific allocation.

## When would automation pay for itself?

The [sensitivity model](support.py) compares 20 accounts under each offer separately. Customers cover infrastructure. Edit the automation block in [cases.json](cases.json) to vary account count, monthly tooling cost, support minutes and percentage saved. Zero savings represents manual service without tooling. Other rows add $500 per month to the portfolio. The threshold rounds monthly tooling cost divided by saved labor per account up to a whole account. It assumes saved time actually reduces labor costs.

| Monthly minutes before automation | Accounts to recover tooling at 50% savings | Managed BYOC margin | Self-hosted margin |
|---:|---:|---:|---:|
| 60 | 19 | 56.71% | 57.08% |
| 120 | 10 | 47.52% | 43.26% |
| 360 | 4 | 10.73% | −12.02% |

At six hours, tooling pays for itself quickly while both offers miss the 30% target. At 20 accounts the modeled monthly fees needed to reach target round up to $393.45 managed and $336.07 self-hosted. These are scenario outputs. Collect actual support time, automation maintenance cost and renewals before making a pricing commitment.

## Capacity and pricing

[Inputs](cases.json) are explicit hypotheses. [The solver](optimize.py) imports the existing host and metering model. It enumerates 48 combinations and maximizes whole bundles per host subject to CPU and RAM, retaining one warm 2 vCPU / 4 GiB guest plus system reserves. Mix counts follow 1/2, 2/4 and 2/8 vCPU/GiB respectively. Bundles cannot split across hosts. Thread counts are sensitivity only pending isolation and contention tests.

Each attempt occupies 30 minutes with 15 minutes at half CPU and 15 minutes waiting. Sleep releases the slot for the wait, pays for stored RAM and adds two seconds of wake time. Failures consume resources without revenue. Occupancy assumes immediate reuse within filled hours. Storage bandwidth, snapshot capacity and demand arrivals can reduce throughput. Downside carries one idle spare across three paid hosts. Support replaces the base monthly allowance per host. USD fields ending in `_u` use millionths, margin uses basis points after 9% variable deductions. Top-up is incremental monthly fleet subscription revenue required for 30% contribution at fixed usage and support. No subscriber count is assumed.

| Physical 2/4, monthly | Successes | Sales | Contribution | Break-even sales |
|---|---:|---:|---:|---:|
| Lab shadow | 5,584 | $124.24 | −$310.94 | $465.93 |
| Lab premium | 5,584 | $315.50 | −$136.90 | $465.93 |
| Sleep premium | 11,143 | $387.29 | −$72.93 | $467.43 |
| Downside premium | 10,925 | $379.71 | −$1,108.07 | $1,597.37 |

Even the best physical case, premium 2/8 with sleep, reaches only 23.79%. It needs another $64.57 monthly rounded up to clear target. Validate demand at premium prices, wake latency, device throughput, actual failure cost and paid occupancy before revisiting hosted launch.

## Subscription alternative

With customers paying infrastructure and $55/hour support, $299 monthly managed BYOC at two hours and $50 control cost yields 37.48%. At six hours it loses 36.10% and needs $622.96 monthly to clear target. Pilot a two-hour cap with opt-in extra support at $91/hour or more. A $199 self-hosted license with one hour and $15 overhead yields 55.82%, conditional on distribution rights and customer operations capacity. Track support minutes and renewal intent per account. Recalculate using invoiced costs and actual paid demand before approving expansion. Contribution excludes company-wide engineering and acquisition spend.
