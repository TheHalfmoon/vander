"""Bind a local rehearsal to a fresh signed time sample, incident and two actual installs."""
import hashlib
import io
import zipfile
import json
import secrets
import time

from runtime.deploy import check
from . import readiness


WIRE = ("3fda7e6df5e6910c38b7ada1f0690f9f34079126e1a6831440abfec500a300e6",
        "243caf3882b31f52d1ea9929e8f16317635d725b55d7de4c5355494c8fa2a80c")


def verify_change(fleet, initial, patch, advisory, component):
    check(advisory=="LOCAL-STATEMENT-503" and component=="Vander-Control-Wire","unmapped advisory")
    for package,expected in zip((initial,patch),WIRE):
        blob, = fleet.db.execute("SELECT data FROM packages WHERE digest=?",(package,)).fetchone()
        check(readiness.digest(blob)==package,"package drift")
        with zipfile.ZipFile(io.BytesIO(blob)) as bundle:
            check(bundle.namelist().count("control/wire.py")==1
                  and readiness.digest(bundle.read("control/wire.py"))==expected,"unreviewed change")
    check(readiness.inventory()["wire"]==WIRE[1],"checkout drift")


def _raw(value):
    return json.dumps(value,sort_keys=True,separators=(",",":")).encode()


def tick(purpose, nonce, at):
    return b"vander-drill-clock-v1\n"+_raw([purpose,nonce,at])


def _stamp(purpose, source, public, previous):
    nonce = secrets.token_hex(32)
    started = time.monotonic_ns()
    at, signature = source(purpose,nonce)
    check(type(at) is int and at>previous and time.monotonic_ns()-started < 2*10**9,
          "stale time sample")
    public.verify(signature,tick(purpose,nonce,at))
    return dict(nonce=nonce,at=at,signature=signature.hex())


def capture(fleet, vm, case, *, advisory, component, due_ns, source, clock_key, last_time, reviewer_key):
    """Quiescent trusted operator only. Anchors are supplied out of band."""
    journal = fleet.journal()
    events = journal["events"]
    observations = [proof["evidence"] for row in events for proof in row["proofs"].values()]
    check(len(events)==13 and len(observations)==6 and len({b["sandbox"] for b in observations})==6,
          "incomplete two-cell exercise")
    initial = events[0]["operation"]["digest"]
    patch = events[1]["operation"]["digest"]
    check(initial!=patch,"no release change")
    verify_change(fleet,initial,patch,advisory,component)
    for name in ("east","west"):
        boots = [b for b in observations if b["name"]==name]
        check([b["package"] for b in boots]==[initial,patch,initial] and
              [b["sequence"] for b in boots]==[1,2,3],"inconsistent return")
    with vm.tx() as db:
        row = db.execute("SELECT * FROM incidents WHERE id=?",(case,)).fetchone()
        approval = db.execute("SELECT decision,signature FROM incident_appeals WHERE incident=?",
                              (case,)).fetchone()
        check(row and row["state"]=="reinstated" and approval and approval["signature"],"unreviewed case")
        reviewer_key.verify(approval["signature"],approval["decision"])
        decision = json.loads(approval["decision"])
        check(decision["case"]==dict(dict(row),state="confirmed")
              and decision["action"]=="vander.incident.reinstate.v1","wrong case")
        history = [list(r) for r in db.execute("""SELECT action,happened FROM audit WHERE
            resource=? AND action LIKE 'incident-%' ORDER BY rowid""",(case,))]
        check([v[0] for v in history]==["incident-"+action for action in
              ("reported","suspended","confirmed","approved","reinstated")],"incomplete history")
        check(decision["issued"]<=history[-2][1]<decision["expires"],"appeal expired")
        sessions = db.execute("SELECT * FROM incident_sessions WHERE incident=?",(case,)).fetchall()
        check(sessions,"no guest incident")
        for s in sessions:
            from control.incidents import _verify
            check(_verify(vm,db,s)==(s["scope"],"guardian",s["gross_u"]),"incident proof mismatch")
        purpose = hashlib.sha256(_raw([advisory,component,due_ns,case,history,journal])).hexdigest()
        stamp = _stamp(purpose,source,clock_key,last_time)
        check(history[-1][1]<=stamp["at"]//10**9 and all(a[1]<=b[1] for a,b in zip(history,history[1:])),
              "incident time order")
        record = readiness.audit(fleet,db,advisory=advisory,component=component,due_ns=due_ns,now_ns=stamp["at"])
    record.update(time_proof=stamp,context=purpose,incident=case,history=history,installed=patch,
                  journal_digest=readiness.digest(_raw(journal)),guest_observations=len(observations),
                  alerts=["patched build rolled back",*record["rehearsal_holds"]])
    return record
