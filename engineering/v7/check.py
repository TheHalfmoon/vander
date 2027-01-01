"""Generate with --build, verify without it. Run in a full Git checkout.

decisions.json is an optional object keyed by requirement or work order ID.
Each entry needs sha, evidence (repo path at sha), implementation, integration,
test, review (pending/partial/pass/fail), remaining, classification (A-F).
For A/B include a review_evidence path at sha, or provide review_sha for a
later review commit. A needs remaining = "none". B/F need external_dependency.
External child overrides use "qualification": {"hardware": "pass", ...}.
E requires founder_approval (evidence path). Orders also need a checks object
with each ORDER_CHECKS key and its status. This validates traceability only.
Acceptance, test results and independent review require human judgment.
"""
import argparse
import csv
import html
import io
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "62743e80f1da34696431f692d23876490ed56f39"
BASE_IMPL = "3e515666f63af4190d6528424002cdfa91fa6da2"
GITHUB = "https://github.com/TheHalfmoon/vander/blob/"
PHASES = ("implementation", "integration", "test", "review")
ORDER_CHECKS = ("original_command", "fixture", "negative_control", "rollback", "telemetry",
                "cost", "profile", "raw_output", "w00_replay", "sign_off")
STATES = {"pending", "partial", "pass", "fail"}
LABELS = dict(A="Fully accepted", B="Engineering complete, external qualification pending",
              C="Partial engineering", D="Unimplemented", E="Approved deferral", F="External blocker")
# Only the named original acceptance criterion is blocked. Revisit all six for local work.
EXTERNAL = {
    "R025": "Obtain an authorized physical SKU, delegated controllers and signed eligibility record",
    "R063": "Obtain matched provider quotes and measured customer retries and support hours",
    "R065": "Capture matched physical VM cohorts with independent accounting and isolation witnesses",
    "R067": "Obtain matched customer successes and three complete 30-day availability periods",
    "R068": "Obtain regional provider evidence, transfer map and regional authorization",
    "R070": "Obtain fresh founder authorization after all commercial gates pass",
}
# External qualification only. These do not excuse missing local software or tests.
QUALIFICATIONS = {
    "hardware": {25, 27, 30, 36, 37, 39, 40, 51, 53, 54, 55, 65, 69},
    "security": {23, 27, 29, 30, 36, 38, 39, 40, 41, 42, 49, 50, 52, 54, 55, 56, 65, 66, 68},
    "customer": {49, 51, 53, 55, 63, 67, 69, 70, 71},
    "commercial": {23, 24, 25, 29, 32, 33, 46, 48, 55, 63, 67, 68, 69, 70},
    "production_authorization": {24, 25, 39, 40, 41, 42, 48, 49, 50, 54, 55, 66, 68, 69, 70},
}
# Additional engineering obligations in execution order. The original criteria remain additive.
SCOPE = {
    27: "PG18 scoped reversible worker writes, authenticated atomic claims, fencing and death witness. Replay after controller loss with active holds. Reject foreign, duplicate and stale writes. Preserve history, expire metadata and exercise pinned rollback.",
    28: "Live request, response and error schemas across Python, TS, CLI and MCP. Exercise cancellation, deadline disconnect mid-stream, lost responses and retry parity.",
    29: "Hosted enrollment and MFA, OIDC and PG membership sync. Race disable against issuance and verify revocation on a second replica.",
    23: "Pin and verify nested VMM and guest artifacts, provenance, licenses, notices and SBOM during install and upgrade. Reject unknown artifacts, malformed manifests and version mismatch.",
    24: "Canary adjacent releases with destination telemetry. Exercise populated upgrades, compatibility checks, failure reports, interrupted recovery, rollback and prior readers.",
    30: "Separate Firecracker guardian with authenticated ownership, guest fencing, independent death proof, controller loss, stale supervisor rejection and orphan cleanup before releasing funds.",
    31: "Revisit 21,120 batches with equivalent native workloads. Compare correctness, CPU, memory, latency, throughput, maintenance and deployment. Apply ADR 5 payback and implement any justified change.",
    32: "Authorize grant issue, renewal, expiry and revocation in budgeted outbox transactions. Reconcile crashes, concurrent renewals, lost responses and duplicates.",
    33: "Reconcile independent usage, historical prices, settlements and refunds against local or sandbox records. Exercise missing, late and duplicate events.",
    36: "Independently own and durably sign sequenced intervals. Rotate keys, recover interrupted accounting and reject inconsistent, missing or replayed records.",
    37: "Persist activity leases, idle grace and authenticated portable snapshots. Race waking after restart and verify billing on real VMs.",
    38: "Encrypt retained snapshots, manage keys and TTL, authorize disposal with durable receipts and storage charges. Reject deleted data across restore.",
    39: "Launch actual Jailer with isolated principals, least privilege and effective CPU, RAM, PID and IO controls. Verify startup denial and cleanup.",
    40: "Enforce tenant DNS, private boundaries and outbound rules in real namespaces. Monitor lifecycle, revoke and roll back using controlled services.",
    41: "Mediate authenticated guest streams and previews with ephemeral credentials, expiry, immediate revocation, audit and cleanup on disconnect or cancel.",
    42: "Exercise synthetic incidents, authorized suspension, independent stop, reclamation, accounting, audit and recovery from mistakes.",
    45: "Exercise authorized guest PTY input, streaming, resize, cancel, timeout, reconnect, retention and revocation across supported clients.",
    46: "Verify signed packages and versioned templates. Install, upgrade, roll back, deny unauthorized dependencies and run Node and Python guests.",
    48: "Integrate payment sandbox, signed idempotent events, disputes, refunds and versioned revocable consent with audit. No live charges.",
    49: "Require consent for encrypted guest recordings, retention, playback, revocation, deletion and audit. Recover interrupted sessions.",
    50: "Mediate graphical Linux guest viewing, authorized takeover, ownership, consent, revocation, audit, recovery and billing.",
    51: "Run concurrent VM siblings with independent writes and budgets, snapshot references, parent isolation, failure recovery, secure disposal and reclamation.",
    52: "Build isolated signed images with verified inputs and limits. Check persistent volume ownership and integrity, mount, upgrade, roll back and clean up.",
    53: "Register separate service processes, account for capabilities and quotas, fairly reserve capacity under contention, drain and reconcile failures.",
    54: "Sign fleet operations, fence stale owners, drain and roll back interrupted rolling updates. Audit recovery and version consistency.",
    55: "Validate provider adapters and independent configuration. Sign delegated offline updates, check versions and revocation, recover installs and roll back.",
    56: "Enforce monotonic deletion records and tombstones when restoring populated historical backups. Audit recovery and preserve unrelated live records.",
    66: "Automate dependency, patch, deployment, incident, approval, rollback and recovery evidence. Check operational readiness.",
    69: "Validate GPU, guest OS and host profiles against explicit qualified capabilities. Deny unsupported configurations without claiming runtime support.",
    71: "Run pinned E2B and Daytona clients against a live service. Record supported auth, creation, execution, files, streams, cancel, pause, resume, fork, termination, errors, retries and cleanup separately from replay.",
}
QUEUE = [f"R{i:03}" for i in SCOPE]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate key {key}")
        result[key] = value
    return result


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def link(sha, path):
    return GITHUB + sha + "/" + quote(path)


def evidence(sha, path, ancestor=BASE):
    require(re.fullmatch("[0-9a-f]{40}", sha) and sha != ancestor, "expected full new commit SHA")
    git("merge-base", "--is-ancestor", ancestor, sha)
    git("merge-base", "--is-ancestor", sha, "HEAD")
    require(re.fullmatch(r"[A-Za-z0-9_./-]+", path) and not path.startswith("/")
            and not set(path.split("/")) & {"", ".", ".."}, "invalid evidence path")
    require(git("cat-file", "-t", sha + ":" + path) == "blob", path)
    return link(sha, path)


def source(path):
    # Detect edited historical inputs even if someone regenerated the dashboard.
    body = (ROOT / path).read_text("utf-8")
    require(body.strip() == git("show", BASE + ":" + path), path + " changed since V6")
    if path.endswith(".json"):
        return json.loads(body, object_pairs_hook=unique)
    return list(csv.DictReader(io.StringIO(body)))


def indexed(rows, ids):
    require([r["id"] for r in rows] == ids, "unexpected IDs or order")
    return {r["id"]: r for r in rows}


def decision(key, record, default, external, remaining, evidence_path, applicable):
    order = key.startswith("W")
    result = dict(classification=default, origin="V6", remaining=remaining,
                  external_dependency=external, sha=BASE_IMPL,
                  evidence_link=link(BASE, evidence_path), review_link=link(BASE, "engineering/v6/review.md"),
                  approval_link="")
    # A historical pass refers only to the original scope. V6 had no phase-level sign-off per R.
    result.update(dict.fromkeys(PHASES, "inherited" if default == "A" else "pending"))
    if default == "C":
        result["implementation"] = "partial"
    if order:
        result.update({"check_" + k: "inherited" if default == "A" else "pending" for k in ORDER_CHECKS})
    for name in QUALIFICATIONS:
        result[name] = "pending" if name in applicable else "outside scope"
    if record is None:
        return result
    mandatory = {"sha", "evidence", "remaining", "classification", *PHASES}
    optional = {"review_sha", "review_evidence", "founder_approval", "external_dependency", "qualification"}
    if order:
        mandatory.add("checks")
    require(isinstance(record, dict) and mandatory <= record.keys() <= mandatory | optional, key + " fields")
    require(all(isinstance(v, str) and v.strip() == v and v for k, v in record.items()
                if k not in {"qualification", "checks"}), key + " empty or invalid value")
    grade, sha = record["classification"], record["sha"]
    require(grade in LABELS and all(record[k] in STATES for k in PHASES), key + " invalid status")
    result.update({k: record[k] for k in mandatory - {"evidence", "checks"}})
    result.update(origin="V7", evidence_link=evidence(sha, record["evidence"]), review_link="")
    if "review_evidence" in record:
        review_sha = record.get("review_sha", sha)
        result["review_link"] = evidence(review_sha, record["review_evidence"], sha if review_sha != sha else BASE)
    require(result["review_link"] or ("review_sha" not in record and record["review"] != "pass"),
            key + " supply independent review evidence")
    overrides = record.get("qualification", {})
    require(isinstance(overrides, dict) and overrides.keys() <= QUALIFICATIONS.keys()
            and all(v in STATES for v in overrides.values()), key + " qualification")
    result.update(overrides)
    result["external_dependency"] = record.get("external_dependency", external)
    if order:
        checks = record["checks"]
        require(isinstance(checks, dict) and checks.keys() == set(ORDER_CHECKS)
                and all(v in STATES for v in checks.values()), key + " order checks")
        result.update({"check_" + k: v for k, v in checks.items()})
    if grade in {"A", "B"}:
        require(all(record[k] == "pass" for k in PHASES)
                and all(v == "pass" for v in record.get("checks", {}).values()), key + " open engineering")
    if grade == "A":
        require(result["remaining"] == result["external_dependency"] == "none"
                and all(result[k] in {"pass", "outside scope"} for k in QUALIFICATIONS), key + " unresolved")
    else:
        require(result["remaining"] != "none", key + " specify remaining action")
    if grade in {"B", "F"}:
        require(record.get("external_dependency", "none") != "none" and any(
            result[k] in {"pending", "partial", "fail"} for k in QUALIFICATIONS), key + " identify dependency")
    if grade == "F":
        require(default == "F" or all(record[k] == "pending" for k in PHASES),
                key + " use C for unfinished engineering or B for completed engineering")
    if grade == "E":
        result["approval_link"] = evidence(sha, record["founder_approval"])
    if grade == "D":
        require(record["implementation"] == "pending", key + " implementation exists")
    return result


def registers(decisions):
    ids = [f"R{i:03}" for i in range(1, 72)]
    extensions = [f"V2-{i:02}" for i in range(1, 11)]
    work = [f"W{i:02}" for i in range(20)]
    plan = indexed(source("docs/vander/requirements.json"), ids)
    orders = indexed(source("docs/vander/orders.json"), work)
    prior = indexed(source("engineering/v6/requirements.csv"), ids + extensions)
    old_orders = indexed(source("engineering/v6/work-orders.csv"), work)
    gaps = indexed(source("engineering/v6/closure.csv"), sorted(QUEUE))
    require(isinstance(decisions, dict) and decisions.keys() <= prior.keys() | orders.keys(), "unexpected ID")
    require(set(QUEUE) == {k for k, r in prior.items() if r["blocker"] == "engineering"}, "queue drift")
    require(EXTERNAL.keys() == {k for k, r in prior.items() if r["blocker"] == "external"}, "external drift")
    tree = set(git("ls-tree", "-r", "--name-only", BASE).splitlines())
    require(all(r["v6_evidence"] in tree for r in prior.values()), "missing historical evidence")
    requirements = {}
    for key, old in prior.items():
        w = old["workstream"]
        if key in plan:
            row = plan[key]
            require((row["order"], row["requirement"], row["verify"]) ==
                    (w, old["requirement"], old["acceptance"]), key + " criterion drift")
        task = gaps.get(key, {})
        number = int(key[1:]) if key in plan else 0
        grade = "C" if task else "F" if key in EXTERNAL else "A"
        external = EXTERNAL.get(key, task.get("external_dependency", "none"))
        # ADR 5 permits retaining the existing language on a negative payback result.
        # Measured demand for a rewrite is not a prerequisite to that decision.
        if external.startswith("none ") or key == "R031":
            external = "none"
        if key == "R071":
            external = "Evidence of client demand for supported mappings"
        pending = EXTERNAL.get(key, task.get("required_change", "none"))
        applicable = {k for k, values in QUALIFICATIONS.items() if number in values}
        status = decision(key, decisions.get(key), grade, external, pending, old["v6_evidence"], applicable)
        requirements[key] = dict(
            id=key, workstream=w, sequence=QUEUE.index(key)+1 if task else "",
            original_status=old["status"], plan_state=plan.get(key, {}).get("state", ""),
            requirement=old["requirement"], acceptance=old["acceptance"],
            original_fixture=orders[w]["fixture"], engineering_scope=SCOPE.get(number, ""),
            **status, owner=old["owner"], required_environment=old["required_environment"],
            existing_tests=task.get("existing_tests", ""), v6_observed=old["observed"],
            v6_missing=old["missing"], v6_integration_gap=old["missing_integration"] if task else "",
            v6_negative_test=old["missing_test"] if task else "", v6_evidence=old["v6_evidence"],
            v6_sha=old["implementation_sha"], v6_external=old["external_dependency"],
            original_reference=plan.get(key, {}).get("reference", ""), v6_class=old["class"])
    results = {}
    for key, row in orders.items():
        old = old_orders[key]
        for current, previous in [("fixture", "original_fixture"), ("command", "original_command"),
                                  ("rollback", "rollback"), ("outcome", "outcome")]:
            require(row[current] == old[previous], key + " " + current + " drift")
        children = [requirements[k] for k in ids if requirements[k]["workstream"] == key]
        applicable = {k for k in QUALIFICATIONS if any(r[k] != "outside scope" for r in children)}
        external = " / ".join(r["id"] + " " + r["external_dependency"] for r in children
                              if r["external_dependency"] != "none") or "none"
        accepted = old["final_acceptance"] == "ACCEPTED"
        status = decision(key, decisions.get(key), "A" if accepted else "C", external,
                          "none" if accepted else old["outstanding_test_and_integration"],
                          "engineering/v6/work-orders.csv", applicable)
        results[key] = dict(
            id=key, owner=row["owner"], depends=" ".join(row["depends"]), outcome=row["outcome"],
            requirements=" ".join(r["id"] for r in children), original_status=old["final_acceptance"],
            **status, original_command=row["command"], original_fixture=row["fixture"], rollback=row["rollback"],
            prerequisites=row["prerequisites"], steps=row["steps"], telemetry=row["telemetry"],
            v6_implementation=old["implementation"], v6_integration=old["integration"],
            v6_test=old["automated"], v6_negative=old["negative"], v6_recovery=old["recovery"],
            v6_review=old["independent_review"], v6_sha=old["implementation_sha"])
    for key, row in results.items():
        if row["classification"] in {"A", "B"}:
            allowed = {"A"} if row["classification"] == "A" else {"A", "B"}
            require(all(requirements[i]["classification"] in allowed for i in row["requirements"].split())
                    and all(results[i]["classification"] in allowed for i in row["depends"].split()),
                    key + " prerequisites open")
    return list(requirements.values()), [requirements[k] for k in QUEUE], list(results.values())


def table(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def dashboard(requirements, queue, orders):
    original = requirements[:71]
    other = [r for r in original if r["id"] not in QUEUE]
    groups = [("Engineering sequence", queue), ("Other original requirements", other),
              ("Work orders", orders), ("V2 extensions · excluded from totals", requirements[71:])]
    page = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vander · Engineering closure</title>
<style>
body{font:16px/1.55 system-ui;color:#153c38;background:#f7f8f2;max-width:70rem;margin:auto;padding:4vw}
header{background:#093c34;color:white;padding:1.6rem;border-radius:1rem}
h1{line-height:1.1;color:#c7f598;margin:.4em 0}a{color:#095e61}
summary{cursor:pointer;padding:.9rem 0}details{border-bottom:1px solid #bdcec7}
dl{display:grid;grid-template-columns:minmax(7rem,23%) 1fr;gap:.5rem;overflow-wrap:anywhere}
dd{margin:0}dt{color:#5a6d66}input,select{padding:.45rem;font:inherit;max-width:90%}
strong{color:#984418}details[data-grade=A] strong{color:#146046}nav{margin:1rem 0}
</style><header>VANDER / V7<h1>Engineering closure</h1>"""
    for label, rows in [("Queue", queue), ("Original requirements", original), ("Work orders", orders)]:
        page += "<p>" + label + " · " + " &nbsp; ".join(
            f"{g} {sum(r['classification'] == g for r in rows)}" for g in LABELS) + "</p>"
    page += "</header><p>" + " · ".join(f"{g} {label}" for g, label in LABELS.items()) + "</p>"
    page += """<p>V6 decisions retain their historical scope. Pending means no full result is recorded here.
External checks concern qualification. An accepted item grants no production authority.</p>
<nav><a href="closure.csv">Queue</a> · <a href="requirements.csv">Requirements</a> ·
<a href="work-orders.csv">Orders</a> · <a href="../../docs/vander/orders.md">Original contract</a></nav>
<label>Search <input id="query" type="search" placeholder="R027, W03, rollback"></label>
<label>Classification <select id="grade"><option value="">All</option>"""
    page += "".join(f"<option>{g}</option>" for g in LABELS) + "</select></label><main>"
    for group, rows in groups:
        page += f"<section><h2>{group}</h2>"
        for r in rows:
            code = r["id"] + " " + r.get("workstream", "")
            title = html.escape(r.get("requirement", r.get("outcome")))
            g = r["classification"]
            page += (f'<details data-grade="{g}" id="{r["id"]}"><summary><strong>{g} · {code}</strong>'
                     f' · {title}</summary><dl>')
            for k, value in r.items():
                if value and k not in {"id", "workstream", "requirement", "outcome", "classification"}:
                    text = html.escape(str(value))
                    if k.endswith("_link"):
                        text = f'<a href="{text}">Open on GitHub</a>'
                    page += f"<dt>{k.replace('_', ' ').capitalize()}</dt><dd>{text}</dd>"
            page += "</dl></details>\n"
        page += "</section>"
    return page + """</main><script>
document.addEventListener('input',()=>{
 const q=document.getElementById('query').value.toLowerCase().trim();
 const g=document.getElementById('grade').value;
 for(const row of document.querySelectorAll('details')){
   row.hidden=(g!==''&&row.dataset.grade!==g)||!row.textContent.toLowerCase().includes(q);
 }
 for(const block of document.querySelectorAll('section')) block.hidden=!block.querySelector('details:not([hidden])');
});
</script></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    path = HERE / "decisions.json"
    decisions = json.loads(path.read_text("utf-8-sig"), object_pairs_hook=unique) if path.exists() else {}
    requirements, queue, orders = registers(decisions)
    outputs = {"requirements.csv": table(requirements), "closure.csv": table(queue),
               "work-orders.csv": table(orders), "dashboard.html": dashboard(requirements, queue, orders)}
    for name, body in outputs.items():
        dest = HERE / name
        if args.build:
            dest.write_bytes(body.encode())
        require(dest.read_text("utf-8") == body, name + " drift")
    print("71 originals, 10 V2 extensions, 30 engineering rows, 20 orders and dashboard match")
    print("V7 decisions:", ", ".join(sorted(decisions)) or "none")


if __name__ == "__main__":
    main()
