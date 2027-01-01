# R039 · Two-principal guardian and delegation checks

**C. Production HOLD.** The [pair coordinator](../../runtime/jailer.py) uses the existing private [guardian transport](../../runtime/guardian.py). The release lock refuses launch before consuming reservations. The WSL checks below use the unprivileged probe and the synthetic delegated drill only.

## Reproduction

Run with a normal Ubuntu user and the pinned development assets. Require an unused transient user scope per delegated drill.

    set -eu
    export VANDER_CELL_ASSETS=$(realpath ../dev-assets)
    python3 -B -m runtime.jailer "$VANDER_CELL_ASSETS"
    python3 -B -m unittest runtime.jailer_test runtime.test_coordinator runtime.test_firecracker
    drill() {
        systemd-run --quiet --user --scope -p Delegate=yes -p RuntimeMaxSec=60s -p TimeoutStopSec=2s python3 -B -m runtime.jailer --delegated-drill
    }
    drill & first=$!
    drill & second=$!
    wait "$first"
    wait "$second"

On WSL2 6.18.33.1, all 29 cases passed without skips. The actual Jailer 1.19.0 still rejected inline io.max with CgroupFormat, then failed ownership change with EPERM. The absent host vander subtree consumed the disposable preparation attempt into quarantine. Temporary files were removed. This refusal happens before VM execution.

The [delegation helper](../../lab/scope.py) constrained two simultaneous development processes in separate temporary leaves. A fixed child waited for attachment, exhausted a 64-task budget using bounded threads and exercised the one-core quota. Both leaves reported one denied task and eight throttled periods. Memory peaks were 8,970,240 and 8,892,416 bytes under the 1 GiB development ceiling. Both were observed empty and removed. These are two processes under the same ordinary user. No memory pressure limit or disk throttle was exercised. The unified hierarchy offered io at user.slice, but its subtree enabled only CPU, memory and PIDs. The subordinate per-user slice lacked io. Requesting delegation alone cannot supply that missing controller.

## Guardian contract

Preserve the [V7 prerequisites](../v7/jailer.md) and the physical host acceptance gate. A trusted supervisor must reserve two distinct plans in one durable host journal. Reservations.qualify_pair consumes each start at most once. It checks private host directories, pre-existing empty leaf limits and the pinned tools before asking the root guardian to bind each policy. The additional bind-isolation operation must associate the launch, image, host, UID, GID, limits and root with a single subsequent provision. The remote service must reject unbound or already used plans. The client verifies both returned peers, opens pidfds, checks every thread and uses the existing Machine lifecycle. It checks the private rootfs device against io.max and requires CPU and device read counters to advance without unexpected device traffic. The backing file must live on the specified block filesystem. Layered storage needs its own validated policy.

The independent isolation-canary request must return the exact ordered pair, cross-identity denial, network denial, effective CPU, memory, PID and I/O enforcement, and watchdog confirmation. The existing transport binds its response to a fresh request and imposes a one-second deadline. The guardian must gather evidence during the live exercise. Each fresh live leaf must start with zero PID denials and record exactly one deliberate refusal during the canary. Any missing evidence refuses the pair. This code never grants tenant launch authority.

On any exception, including a lost provision acknowledgement, the supervisor quarantines all consumed claims before asking for individual fence-and-clean decisions. Each requires an empty owner list, positive fencing and cleanup confirmations, and local absence of the jail and leaf. A failed first fence still allows a cleanup attempt for the other claim. After interruption, reopen the original exclusive Reservations database and call drain with the original plans. Repeated drain skips retired claims. It never reissues a launch. Unexpected boot or missing guardian leaves the claim quarantined.

The [contract tests](../../runtime/jailer_test.py) substitute the guardian, machines and observations for positive pair cases. They reject stale counters, reused peer PIDs, missing device proof, process exit and inconsistent cleanup. Successful two-principal Jailer operation still needs a separately implemented and independently authorized privileged guardian with these operations, secure path ownership through exec, actual resource and network canaries, and an isolated host with a delegated backing-device controller. No such endpoint was contacted or installed. No system policy or persistent host configuration was changed.
