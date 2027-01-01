# R053 · Dispatch from process reservations

The [local scheduler](../../runtime/guest_dispatch.py) uses the existing
[transactional queue](../../runtime/placement.py), tenant rotation, quota,
spare placement, drain and recovery logic. It has its own worker inventory,
database and capacity policy. Production admission is unchanged. The only
guest is the sealed development calculator with one vCPU and 256 MiB RAM.
Explicit production shape requests fail.

## Operator contract

Use an absolute private Linux directory owned by the ordinary operator,
mode 0700. Open one LocalScheduler per process. Each Worker builds a verified
sealed image from the development assets and independently reads its own KVM
API, online affinity and RAM. Register distinct worker names for each new
incarnation. Keep one process as an unused spare. All processes share one
physical memory budget. Two simultaneous guest reservations are the upper
bound. The scheduler applies the existing upstream memory check for 1 GiB
per reserved slot. A spare on this machine is a logical reserve only.

Use Worker.heartbeat before ten seconds elapse and immediately before a
batch if needed. Only the enrolled process can refresh its incarnation.
Inventory requires a matching kernel boot ID, process ID, process start
time and sealed image. An expired, dead or draining assignment appears in
reconcile. A fresh matching spare is required at reservation and dispatch.

1. Submit a fresh identity, tenant and development image digest to
   LocalScheduler.submit. Call reserve until it returns None. Deliver the
   returned Launch to its assigned worker via the trusted local pipe.
2. Inside Worker.run the independent guardian binds a nonce, secret, kernel
   boot and scope before the controller commits its one-use dispatch row.
   The worker checks placement again under the writer lock. A committed
   claim prevents another boot after a lost acknowledgment. The worker
   executes one bounded sum over vsock and yields its verified result.
3. Exit the context to stop. Call release(name, key) or pass a fresh
   replacement identity for a new epoch. The scheduler checks the guardian
   receipt and confirms that the scope is empty or gone. Treat missing
   evidence as pending. Retry verification after guardian cleanup. A stale
   or drained reservation without a dispatch row can instead be permanently
   sealed under the writer lock. No guest boot can follow that transition.
4. Inspect allocations, dispatches, pending and the guardian files after
   controller loss. A row marked observed records calculator completion.
   It grants no stop authority. Use the release path for every assignment.
   Never edit rows or remove the evidence directory while work is outstanding.

## Reproduction and limits

    export VANDER_CELL_ASSETS=/absolute/path/to/assets
    python3 -B -m unittest -v runtime.test_guest_dispatch runtime.test_placement runtime.test_coordinator

All 11 tests passed in Ubuntu WSL2. The [live exercise](../../runtime/test_guest_dispatch.py)
starts three independent worker processes. A deliberate eleven-second clock
offset makes an unused reservation stale. After a refresh, three concurrent
schedulers place two tenant heads on distinct workers. Both Firecracker guests
compute five. One result is withheld from the controller. A retry cannot launch
another VM, and release while live fails. That worker drains and receives
SIGKILL. The survivor completes normally. The interrupted identity is replaced
at epoch two after authenticated fencing. Four distinct stop receipts remain
and no active allocation survives.

The directory, SQLite database, clocks and same-UID processes are trusted.
There is no cross-machine transport or external signing authority. Heartbeat
loss blocks new dispatch and triggers reconciliation. It does not prove a
stop. A missing guardian receipt after host loss requires independent operator
recovery. Work here is a fixed, side-effect-free computation. Never replay an
ambiguous customer mutation on the strength of a fence. Physical reserve
capacity, independent distributed fencing, production density and commercial
readiness remain unqualified.
