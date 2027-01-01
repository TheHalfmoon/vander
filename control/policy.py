"""Validated local capacity. One configuration per service group."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Limits:
    workers:int=1
    slots:int=2
    seconds:int=3
    retention:int=3600

    def __post_init__(self):
        if not all(type(x) is int for x in vars(self).values()):
            raise ValueError('integer limits required')
        if not (1<=self.workers<=8 and self.workers<=self.slots<=self.workers*3
                and 1<=self.seconds<=30 and 60<=self.retention<=86400):
            raise ValueError('invalid worker capacity, duration or retention')

    @property
    def queue_seconds(self):
        return 4+((self.slots-1)//self.workers)*(self.seconds+3)
