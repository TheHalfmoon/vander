# R053 Â· Local fleet placement

Run `python -B -m unittest runtime.test_placement -v` from the checkout with cryptography >= 40.
Use one runtime.placement.Scheduler per controller connection to a single durable local SQLite
file. Supply the independent enrollment and stop verifier required by Coordinator. The trusted
controller submits fixed 2 vCPU, 4352 MiB reservations. Call reserve until it returns None.
Only the Scheduler queue should admit new work on this database. Legacy direct place callers
would bypass fairness.

Tenant heads compete by least recent service then arrival. Blocked profiles retain FIFO within
their tenant. A transaction combines selection, the Pool two-slot quota, spare checks, allocation
and queue removal. The reserved spare remains empty. Heartbeat loss or drain sends assignments
to reconcile. Only an independently proved stop permits recover to atomically retire the
old identity and enqueue a fresh identity at the next epoch. With no healthy reserve, or no
proof, wait for operator recovery. A controller can inspect durable allocations after a lost
reply. Reservation does not launch a guest.

The tests run three simultaneous signed synthetic inventory services over local pipes, terminate
one, advance the test clock and supply a test fence. Six concurrent controller threads contend
for ten slots. These results cover local scheduling only. The test keys and capability reports
do not establish device isolation, physical cross-host fencing, host independence, or HA.
