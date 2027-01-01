"""Generate V8 registers from the validated V7 baseline and revision-bound decisions."""
import argparse
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from engineering.v7 import check as prior

BASE = "8f9a96df850ee3311722ac781e8f055712096480"
SEQUENCE = "R023 R032 R036 R037 R038 R039 R040 R041 R042 R046 R048 R049 R050 R051 R052 R053 R054 R055 R056 R066 R071".split()


def generate():
    updates = json.loads((HERE / "updates.json").read_bytes(), object_pairs_hook=prior.unique)
    prior.require(list(updates) == SEQUENCE[:len(updates)], "decisions must be sequential")
    tables = {}
    for name in ("requirements", "closure", "work-orders"):
        path = "engineering/v7/" + name + ".csv"
        prior.require(prior.git("rev-parse", BASE + ":" + path) == prior.git("hash-object", path),
                      "V7 baseline drift")
        with (prior.ROOT / path).open(encoding="utf8", newline="") as stream:
            tables[name] = list(csv.DictReader(stream))
    rows = tables["requirements"]
    orders = tables["work-orders"]
    queue = {r["id"]:r for r in rows if r["classification"] == "C"}
    prior.require(list(r["id"] for r in tables["closure"] if r["classification"]=="C")
                  == SEQUENCE and set(queue)==set(SEQUENCE), "wrong scope")
    for r in rows:
        key = r["id"]
        r.update(v7_class=r["classification"], v8_sequence="", v8_result="inherited", v8_tests="")
        if key not in queue:
            continue
        r.update(v8_sequence=str(SEQUENCE.index(key)+1), v8_result="pending")
        if key in updates:
            data = updates[key].copy()
            tests = data.pop("tests")
            prior.require(isinstance(tests,str) and tests.strip(), key+" tests")
            prior.require(data["sha"] != BASE, key+" stale revision")
            prior.git("merge-base","--is-ancestor",BASE,data["sha"])
            applies = {q for q in prior.QUALIFICATIONS if r[q]!="outside scope"}
            record = prior.decision(key,data,"C",r["external_dependency"],r["remaining"],
                                    r["v6_evidence"],applies)
            r.update(record)
            r.update(origin="V8",v8_result="reviewed" if record["review_link"] else "awaiting review",
                     v8_tests=tests)
    focus = [queue[k] for k in SEQUENCE]
    all30 = [next(r for r in rows if r["id"]==old["id"]) for old in tables["closure"]]
    prior.require(len(rows)==81 and len(orders)==20 and len(all30)==30, "baseline size")
    decisions = json.loads((HERE/"orders.json").read_bytes(),object_pairs_hook=prior.unique)
    ids = {item["id"]:item for item in rows}
    by_order = {order["id"]:order for order in orders}
    prior.require(list(decisions)==list(by_order),"work-order decisions missing")
    for order in orders:
        key = order["id"]
        linked = [ids[r] for r in order["requirements"].split()]
        parents = [by_order[w] for w in order["depends"].split()]
        order["v8_disposition"] = decisions[key]
        order["v8_evidence"] = " ".join(r["id"] for r in linked if r["origin"]=="V8")
        order["v8_open"] = " ".join(r["id"] for r in linked+parents if r["classification"] not in ("A","B"))
        if order["classification"] in ("A","B"):
            prior.require(not order["v8_open"],key+" dependency drift")
    page = prior.dashboard(rows,all30,orders).replace("VANDER / V7","VANDER / V8").replace(
        "Queue</a>",'V8 queue</a> · <a href="original-30.csv">All thirty</a>').replace(
        "Queue ·", "Original queue ·").replace("Engineering sequence","Original engineering sequence")
    page = page.replace("<main>",'<p><a href="resume.md">Current checkpoint</a> · <a href="acceptance.md">Test evidence</a> · <a href="self-hosted.md">Installation</a></p><main>')
    return {"requirements.csv":prior.table(rows), "work-orders.csv":prior.table(orders),
            "closure.csv":prior.table(focus), "original-30.csv":prior.table(all30), "dashboard.html":page}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build",action="store_true")
    args = parser.parse_args()
    for name, data in generate().items():
        if args.build:
            (HERE/name).write_bytes(data.encode())
        prior.require((HERE/name).read_bytes()==data.encode(),name+" drift")
    print("V8 registers match. 21 focus, 30 engineering, 71 originals, 10 extensions, 20 orders.")
