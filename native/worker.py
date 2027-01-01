"""Benchmark worker for trusted generated records only."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from control.store import Store, DEFAULT
from control.service import box_view, outcome
from runtime.fleet import fair_order
from runtime.adapter import reconcile

store = Store.__new__(Store)
store.prices = DEFAULT
states = ("pending", "failed", "succeeded")
fast = __name__ == "__main__" and sys.argv[1] == "fast"


def process(kind, xs):
    if kind == "s":
        if fast:
            buckets = {}
            for i, x in enumerate(xs):
                buckets.setdefault(x, []).append(i)
            return [i for row in __import__("itertools").zip_longest(*buckets.values())
                    for i in row if i is not None]
        return [i for _, i in fair_order((x, i) for i, x in enumerate(xs))]
    if kind == "m":
        if fast:
            return [x * 25600000 + (x+1) * 32768000 for x in xs]
        return [store.units(x, (x+1)*4096) for x in xs]
    if kind == "b":
        # Store.adjust admission predicate across eight nested limits, no DB.
        remaining = list(range(207, 199, -1))
        out = []
        for x in xs:
            ok = x <= remaining[-1] if fast else all(x <= r for r in remaining)
            if ok:
                remaining = [r-x for r in remaining]
            out.append(int(ok))
        return out
    if kind == "l":
        if fast:
            return [states[x % 3] for x in xs]
        return [outcome({"id": x, "box": 1}, {"state": states[x % 3], "reason": None},
                        {})["status"] for x in xs]
    if kind == "u":
        # Retain newest sample per slot, suppress stale and duplicate records.
        latest = {}
        out = []
        for x in xs:
            slot, seq = x % 4, x // 4
            if fast:
                latest[slot] = max(latest.get(slot, -1), seq)
            elif slot not in latest or latest[slot] < seq:
                latest[slot] = seq
            out.append(latest[slot])
        return out
    if kind == "q":
        if fast:
            return [x+1 for x in xs]
        return [box_view({"id": 1, "state": "RUNNING", "revision": x+1})["revision"]
                for x in xs]
    if kind == "j":
        if fast:
            return ''.join('data: {"seq": %d}\n\n' % x for x in xs)
        return ''.join('data: '+json.dumps({"seq": x})+'\n\n' for x in xs)
    if kind == "h":
        if fast:
            return ["RETIRED" if x & 1 and x % 3 == 0 else
                    "ADOPT" if not x & 1 and x % 3 == 1 else "QUARANTINE" for x in xs]
        return [reconcile(1, [1]*(x % 3), bool(x & 1)) for x in xs]
    raise ValueError(kind)


if __name__ == "__main__":
    print("ready", flush=True)
    for line in sys.stdin:
        result = process(line[0], [ord(c)-97 for c in line[1:-1]])
        print(result if isinstance(result, str) else ' '.join(map(str, result)), flush=True)
