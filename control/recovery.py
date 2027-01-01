"""Operator-only recovery for a quarantined linux-dev launch.

Pin an independently provisioned Ed25519 public key at controller startup.
The witness must durably prevent any delayed launch, confirm an empty worker
scope and sign message(binding, observed_at). Never accept a public key from
the request. Timeouts or local PID absence alone cannot produce a proof.
"""
import hashlib
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import jobs
from .store import Problem, need


def message(binding, observed_at):
    return b"vander.linux-dev.stop.v1\0" + json.dumps(
        dict(binding=binding, observed_at=observed_at, fenced=True, empty=True),
        sort_keys=True, separators=(",", ":")).encode("ascii")


def lookup(db, operation):
    row = db.execute("""SELECT j.*, b.task FROM jobs j JOIN boxes b ON j.box=b.id
                      JOIN operations o ON o.id=j.id AND o.box=b.id
                      WHERE j.id=? AND o.action='commands'""", (operation,)).fetchone()
    need(row and row["lease"], 409, "NO_LAUNCH")
    binding = dict(operation=row["id"], task=row["task"], box=row["box"],
                   lease=row["lease"], deadline=row["deadline"])
    return row, binding


class Recovery:
    def __init__(self, service, witness_public_key_bytes):
        need(service.mode == "linux-dev", 403, "WRONG_BACKEND")
        self.service = service
        self.key = Ed25519PublicKey.from_public_bytes(witness_public_key_bytes)
        self.actor = "witness/" + hashlib.sha256(witness_public_key_bytes).hexdigest()

    def binding(self, operation):
        with self.service.job_tx(operation) as db:
            job, binding = lookup(db, operation)
            need(job["state"] == "quarantine", 409, "NOT_QUARANTINED")
            return binding

    def accept(self, operation, proof):
        """Accept {observed_at: integer UTC seconds, signature: lowercase hex}."""
        need(type(proof) is dict and set(proof) == {"observed_at", "signature"}, 400, "PROOF")
        observed, signature = proof["observed_at"], proof["signature"]
        need(type(observed) is int and 0 < observed < 2**63 and type(signature) is str
             and re.fullmatch("[a-f0-9]{128}", signature), 400, "PROOF")
        service = self.service
        with service.job_tx(operation) as db:
            job, binding = lookup(db, operation)
            payload = message(binding, observed)
            try:
                self.key.verify(bytes.fromhex(signature), payload)
            except InvalidSignature:
                raise Problem(403, "WITNESS_SIGNATURE") from None
            receipt = hashlib.sha256(payload + bytes.fromhex(signature)).hexdigest()
            result = dict(operation=operation, box=binding["box"], receipt=receipt, charged_u=0)
            if db.execute("""SELECT 1 FROM audit WHERE id=? AND actor=? AND resource=?
                           AND action='witness-stop'""", (receipt, self.actor, operation)).fetchone():
                need(job["state"] == "failed" and job["reason"] == "WITNESSED_STOP", 409, "HISTORY")
                return result
            now = int(service.clock())
            need(job["state"] == "quarantine" and job["reason"] == "STOP_UNCONFIRMED",
                 409, "NOT_QUARANTINED")
            need(job["deadline"] <= observed <= now < observed + 30, 409, "STALE_PROOF")
            box = service.getbox(db, binding["box"], binding["task"])
            need(box["state"] in ("READY", "STOPPING") and box["hold_day"] and
                 service.budget(db, "box/" + box["id"])["held"] == service.hold, 409, "HOLD")
            need(not db.execute("SELECT 1 FROM samples WHERE id=? UNION ALL SELECT 1 FROM journal WHERE id=?",
                                (operation, operation)).fetchone(), 409, "ALREADY_SETTLED")
            # Empty scope proves termination only. A prepaid worker may have
            # completed billable work before its measurement transaction.
            need(not hasattr(service, "record_completion"), 409, "MEASUREMENT_REQUIRED")
            jobs.fail(service, db, job, "WITNESSED_STOP")
            service.stop(db, box, box["state"] == "STOPPING" or box["expires"] <= now)
            db.execute("INSERT INTO audit VALUES(?,?,?,?,?)",
                       (receipt, now, self.actor, "witness-stop", operation))
            db.execute("INSERT INTO outbox(event) VALUES(?)", (receipt,))
            return result
