"""Evaluate capacity under fixed demand mixes. USD in integer micro-units."""
import json
import sys
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "docs" / "vander"))
from model import I, charge, ceil, usd, example

CONFIG = json.loads((HERE / "cases.json").read_text("utf8"))
U = 1_000_000
KEEP = F(10000-sum(I["fee_bp"].values()), 10000)


def pack(basis, shapes, mix):
    """Repeat one demand bundle while retaining one 2/4 warm slot."""
    if basis not in ("threads", "physical") or len(mix) != len(shapes):
        raise ValueError("Invalid host mix")
    if not any(mix) or any(type(x) is not int or x<0 for x in mix):
        raise ValueError("Invalid counts")
    cpu = I["threads" if basis=="threads" else "cores"] - I["cpu_reserve"] - 2
    overhead = I["guest_overhead_mib"]
    ram = (I["gib"]-I["ram_reserve"]-4)*1024 - overhead
    used_cpu = sum(n*v for n,(v,g) in zip(mix,shapes))
    used_ram = sum(n*(1024*g+overhead) for n,(v,g) in zip(mix,shapes))
    groups = min(cpu//used_cpu, ram//used_ram)
    if groups<=0:
        raise ValueError("Infeasible placement")
    return groups, cpu-groups*used_cpu, ram-groups*used_ram


def floor_sales(cost, target_bp):
    amount = KEEP - F(target_bp,10000)
    if cost < 0 or not 0 < amount <= KEEP:
        raise ValueError("Invalid cost or margin")
    sales = ceil(cost / amount)
    while (int(sales*KEEP)-cost)*10000 < target_bp*sales:
        sales += 1
    return sales


def evaluate(case, basis, mix, offer, cfg=CONFIG):
    shapes = cfg["shapes"]
    repeats, unused, stranded = pack(basis,shapes,mix)
    hosts, spare = case["hosts"],case["spare"]
    fill, failed, pause = case["occupancy"],case["failed"],case["pause_s"]
    if not (0<=spare<hosts and 0<fill<=100 and 0<=failed<100 and 0<=pause<=900):
        raise ValueError("Invalid scenario")
    slots = repeats*sum(mix)*(hosts-spare)
    # 900 s compute at 50% duty, 900 s wait. Optional two second wake.
    active = 1800-pause+(2 if pause else 0)
    attempts_per_shape = (repeats*(hosts-spare)*I["hours"]*3600*fill//(100*active))
    paid = attempts_per_shape*(100-failed)//100
    successes = paid*sum(mix)
    if not successes:
        raise ValueError("No completed jobs")
    sales = 0
    storage = F(0)
    rates = cfg["offers"][offer]
    for n,(v,g) in zip(mix,shapes):
        stored = pause*g*1024*U
        price = charge((450+int(bool(pause)))*v*U, active*g*1024*U, stored, rates)
        sales += int(price)*n*paid
        storage += F(n*attempts_per_shape*pause*g*cfg["storage_cost_u_per_gib_hour"],3600)
    costs = dict(I["monthly_usd"],support=case["support"])
    fixed = hosts*(I["rent_usd"]+sum(costs.values()))*U+ceil(storage)
    net = int(sales*KEEP)-fixed
    return dict(slots=slots,free_cpu_per_host=unused,free_mib_per_host=stranded,
                successes=successes,sales_u=sales,contribution_u=net,
                margin_bp=net*10000//sales if sales else None,
                cost_per_success_u=ceil((fixed+sales*(1-KEEP))/successes),
                break_even_u=floor_sales(fixed,0),
                monthly_topup_u=max(0,floor_sales(fixed,cfg["target_bp"])-sales))


def contract(row,cfg=CONFIG):
    cost=(row["control"]+row["support_hours"]*cfg["hourly_support"])*U
    sales=row["fee"]*U
    return dict(name=row["name"],price_u=sales,margin_bp=(int(sales*KEEP)-cost)*10000//sales,
                minimum_u=floor_sales(cost,cfg["target_bp"]))


def report(cfg=CONFIG):
    # Compare homogeneous packs to a mandatory one-of-each mix.
    results=[]
    for c in cfg["cases"]:
        for b in cfg["basis"]:
            for o in cfg["offers"]:
                for m in [(1,0,0),(0,1,0),(0,0,1),(1,1,1)]:
                    results.append(dict(case=c["name"],basis=b,offer=o,mix=list(m),
                                        **evaluate(c,b,m,o,cfg)))
    return dict(version=cfg["version"],scenarios=results,
                contracts=[contract(x,cfg) for x in cfg["contracts"]],
                reference_30min_u={k:v//16 for k,v in example().items()})


if __name__=="__main__":
    print(json.dumps(report(),indent=2))
