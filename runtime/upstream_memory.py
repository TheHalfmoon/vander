"""E2B Runtime ordinary-page memory placement, modified for Vander.
Copyright 2023 FoundryLabs, Inc. Apache-2.0, see upstream_LICENSE.
https://github.com/e2b-dev/runtime/blob/c775685f83091842c5887ef5a14116efda6a157b/packages/api/internal/orchestrator/placement/memory_compatibility.go
Ported from Go. Use integer percentages, local Linux counters and mandatory limits.
"""
from dataclasses import dataclass
from pathlib import Path


def fork_fits(requested, concurrency):
    """Modified sandbox_fork.go admission at the same pin, packages/api/internal/handlers.
    A paused Vander parent still holds one slot. Reject invalid policy data.
    """
    count = 1 if requested is None else requested
    return (type(count) is int and type(concurrency) is int and
            1 <= count <= 100 and count < concurrency)


@dataclass(frozen=True)
class Metrics:
    total: int
    used: int
    page_size: int
    pages: int
    pages_used: int
    reserved: int
    allocated: int = 0


def admission(node, requested_mib, *, ordinary=(), huge=(), limit=90, max_overcommit=100):
    """Port of MemoryAdmission for ordinary requests, with in-flight MiB per placement."""
    ordinary, huge = tuple(ordinary), tuple(huge)
    if (any(type(x) is not int or x < 0 for x in (*vars(node).values(), *ordinary, *huge,
                                                   requested_mib, limit, max_overcommit))
            or not requested_mib or not node.page_size or node.used > node.total
            or not 0 < limit <= 100 or not max_overcommit):
        return False
    # withinUsedMemoryLimit
    pending_mib = requested_mib + sum(ordinary)
    pending_huge_mib = sum(huge)
    pool = node.pages * node.page_size
    pending_pages = ((pending_huge_mib << 20) + node.page_size - 1) // node.page_size
    committed = node.pages_used + node.reserved + pending_pages
    borrowed = (committed - min(committed, node.pages)) * node.page_size
    used = node.used - min(node.used, pool) + borrowed + (pending_mib << 20)
    available = node.total - pool
    if 100 * used > limit * available:
        return False
    # withinMaxOvercommit and the ordinary branch of overcommitCapacityBytes
    allocated = node.allocated + ((pending_mib + pending_huge_mib) << 20)
    return 100 * allocated <= max_overcommit * node.total


def can_place(requested_mib):
    """Read one host snapshot. The caller serializes this single-VM development cell."""
    try:
        counters = {}
        expected = {"MemTotal", "MemAvailable", "Hugepagesize", "HugePages_Total",
                    "HugePages_Free", "HugePages_Rsvd", "Hugetlb"}
        for line in Path("/proc/meminfo").read_text("ascii").splitlines():
            key, _, raw = line.partition(":")
            if key not in expected:
                continue
            fields = raw.split()
            units = [] if key.startswith("HugePages_") else ["kB"]
            if key in counters or fields[1:] != units or not fields[0].isdecimal():
                return False
            counters[key] = int(fields[0]) * (1024 if units else 1)
        total = counters["MemTotal"]
        pages = counters["HugePages_Total"]
        size = counters["Hugepagesize"]
        free = counters["HugePages_Free"]
        if counters["Hugetlb"] != pages * size or counters["HugePages_Rsvd"] > free:
            return False  # Unmodelled mixed-size pool or incoherent snapshot.
        node = Metrics(total, total - counters["MemAvailable"], size, pages,
                       pages - free, counters["HugePages_Rsvd"])
        return admission(node, requested_mib)
    except (OSError, ValueError, IndexError, KeyError):
        return False
