# Calculated scenarios

USD, rounded down to microdollars. See [assumptions](economics.md).

|Mix|Live|Sessions¹|Free MiB²|Sales/mo|Contribution/mo|Margin bp|Break-even occupancy bp|90d cash³|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|legacy full|16|64|65536|957.760000|447.561600|4673|4865|181422.000000|
|legacy quarter|16|64|65536|519.760000|48.981600|942|8965|181422.000000|
|pilot light|13|52|53760|211.152500|-231.851225|-10981|11034|181422.000000|
|pilot full|13|52|53760|422.305000|-39.702450|-941|11034|181422.000000|
|pilot busy|13|52|53760|778.180000|284.143800|3651|5988|181422.000000|
|parked resident|13|52|53760|303.680000|-147.651200|-4863|15343|181422.000000|
|idle free|13|52|53760|0.000000|-424.000000|—|—|181422.000000|
|memory heavy|12|48|4864|569.619000|94.353290|1656|6953|181422.000000|
|small|27|108|50176|435.591000|-27.612190|-634|9093|181422.000000|
|burstable 2x|25|100|1536|690.306250|204.178687|2957|5738|181422.000000|
|three N+1|26|104|53760|838.916000|-508.586440|-6063|14163|184266.000000|
|three best effort|39|156|53760|1258.374000|-126.879660|-1009|9442|184266.000000|
|three memory|24|96|4864|1481.316000|75.997560|513|8965|184266.000000|
|physical only|5|20|88576|162.425000|-276.193250|-17005|28687|181422.000000|

¹ Perfect staggering at 25% residence. ² Per serving host after reserves and warm VM where applicable. ³ Includes payroll and setup before receipts.

## Eight hours

- Vander USD 0.356000
- E2B USD 1.324800
- Northflank USD 0.533360
- Daytona SMT USD 0.926400
- Daytona two cores USD 1.491200
- Vercel USD 1.190400
- Blaxel USD 1.324800
- Sprites 4GB USD 0.854000

## Per success including pause and wake

- 0 extra attempts per 100 successes → USD 0.358424
- 10 extra attempts per 100 successes → USD 0.394024
- 50 extra attempts per 100 successes → USD 0.536424
- 100 extra attempts per 100 successes → USD 0.714424
