"""Single-writer fixed-shape placement. Reserved failover cell never receives work."""
from dataclasses import dataclass
from threading import Lock
from collections import deque


@dataclass
class Cell:
    name: str
    cores: int
    mib: int
    profile: str
    spare: bool = False
    draining: bool = False
    healthy: bool = True
    used: int = 0

    @property
    def capacity(self):
        return max(0, min((self.cores-4)//2, (self.mib-16384)//4352)-1)


class Pool:
    def __init__(self, cells):
        self.cells = {c.name:c for c in cells}
        if len(self.cells) != len(cells):
            raise ValueError("duplicate cell")
        self.lock = Lock()
        self.leases = {}
        self.history = {}
        self.revision = 0

    def drain(self, name):
        with self.lock:
            self.cells[name].draining = True
            self.revision += 1

    def place(self, launch_id, tenant, profile, revision):
        with self.lock:
            if launch_id in self.history:
                if self.history[launch_id] != (tenant, profile):
                    raise ValueError("conflict")
                if launch_id not in self.leases:
                    raise ValueError("retired")
                return self.leases[launch_id]
            if revision != self.revision:
                raise ValueError("stale revision")
            available = [c for c in self.cells.values()
                         if c.healthy and not c.draining and c.profile == profile]
            spare = max((c.capacity for c in available if c.spare and not c.used), default=0)
            if any(c.used > spare for c in self.cells.values() if c.profile == profile):
                raise RuntimeError("failure reserve exhausted")
            choices = [c for c in available if not c.spare and c.used < min(c.capacity,spare)]
            if not choices or sum(self.history[k][0]==tenant for k in self.leases)>=2:
                raise RuntimeError("insufficient capacity or quota")
            chosen = max(choices, key=lambda c:(c.mib-4352*c.used,c.cores-2*c.used,c.name))
            chosen.used += 1
            self.history[launch_id] = tenant, profile
            self.leases[launch_id] = chosen.name
            self.revision += 1
            return chosen.name

    def release(self, launch_id, *, stopped):
        if stopped is not True:
            raise RuntimeError("fence required")
        with self.lock:
            name = self.leases.pop(launch_id, None)
            if name is not None:
                self.cells[name].used -= 1
                self.revision += 1


def fair_order(requests):
    """Round robin over identical 2/4 jobs, preserving tenant FIFO."""
    tenants = {}
    for tenant, job in requests:
        tenants.setdefault(tenant, deque()).append(job)
    active = deque(tenants)
    while active:
        tenant = active.popleft()
        yield tenant, tenants[tenant].popleft()
        if tenants[tenant]:
            active.append(tenant)
