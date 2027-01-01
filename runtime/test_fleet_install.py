"""Separate development deployment authority, never a production host gate."""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .fleet_install import CELLS, PREVIOUS, DevelopmentFleet, Operation, _incarnation, _proof, exercise


@unittest.skipUnless(sys.platform=="linux","Linux boot identity")
class Enrollment(unittest.TestCase):
    def setUp(self):
        self.owner = Ed25519PrivateKey.generate()
        self.signers = {name:Ed25519PrivateKey.generate() for name in CELLS}
        self.keys = {(n,_incarnation(n)):k.public_key() for n,k in self.signers.items()}
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = root/"fleet"
        self.fleet = DevelopmentFleet(self.db,self.owner.public_key(),self.keys)
        self.addCleanup(self.fleet.db.close)
        self.now = time.time_ns()
        self.op = Operation("local",1,"operator","bootstrap",hashlib.sha256(b"fixture").hexdigest(),
                            "","",self.now+30*10**9)
        self.sig = self.owner.sign(self.op.message())

    def evidence(self, **changes):
        proofs = {}
        for name,key in self.signers.items():
            event = dict(name=name,sequence=1,boot=_incarnation(name),at_ns=self.now,package=self.op.digest,
                         challenge=list(range(8)),cpu_us=1,empty=True,
                         result=dict(sum=28,count=8,min=0,max=7,sequence=1))
            event.update(changes)
            proofs[name] = dict(evidence=event,signature=key.sign(_proof(self.op,event)).hex())
        return proofs

    def test_evidence(self):
        changed = self.evidence()
        changed["west"]["evidence"]["cpu_us"] = 5
        missing = self.evidence()
        del missing["east"]["evidence"]["sequence"]
        missing["east"]["signature"] = self.signers["east"].sign(_proof(self.op,missing["east"]["evidence"])).hex()
        for proofs in ({},missing,self.evidence(sequence=True),self.evidence(sequence=2),changed,self.evidence(empty=False),self.evidence(boot="unknown"),
                       self.evidence(result={}),self.evidence(at_ns=self.now-31*10**9)):
            with self.assertRaises(PermissionError):
                self.fleet.publish(self.op,self.sig,proofs,b"fixture")
            self.assertEqual(self.fleet.db.execute("SELECT count(*) FROM boot_log").fetchone(),(0,))
        self.fleet.publish(self.op,self.sig,self.evidence(),b"fixture")
        with self.assertRaises(PermissionError):
            self.fleet.reserve()
        self.assertEqual(len(self.fleet.journal()["events"]),1)
        with self.fleet.db:
            self.fleet.db.execute("DELETE FROM boot_log WHERE name='west'")
        with self.assertRaises(PermissionError):
            self.fleet.journal()

    def test_rollback_rejects_old_sequence(self):
        from dataclasses import replace
        self.fleet.publish(self.op,self.sig,self.evidence(),b"fixture")
        for revision,sequence in ((2,2),(3,1)):
            op = replace(self.op,revision=revision,action="confirm",host="east",boot=_incarnation("east"))
            data = self.evidence(sequence=sequence)["east"]["evidence"]
            self.fleet.proofs = {"east":dict(evidence=data,
                signature=self.signers["east"].sign(_proof(op,data)).hex())}
            if revision==2:
                self.fleet._record(op,"east",self.now)
            else:
                with self.assertRaisesRegex(PermissionError,"sequence"):
                    self.fleet._record(op,"east",self.now)

    def test_stale(self):
        with self.fleet.db:
            self.fleet.db.execute("UPDATE workers SET seen=0 WHERE name='west'")
        with self.assertRaises(PermissionError):
            self.fleet.publish(self.op,self.sig,self.evidence(),b"fixture")

    @unittest.skipUnless(os.getenv("VANDER_FLEET_PREVIOUS"),"verified predecessor and Linux KVM")
    def test_live(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            report = exercise(Path(tmp),Path(os.environ["VANDER_CELL_ASSETS"]).resolve(),
                              Path(os.environ["VANDER_FLEET_PREVIOUS"]))
        self.assertFalse(report["production"])
        self.assertEqual(report["revisions"],13)
        self.assertEqual(len(report["journal"]["events"]),13)
        self.assertEqual(report["previous"],PREVIOUS)
        self.assertNotEqual(report["current"],PREVIOUS)
        self.assertEqual(len({b["sandbox"] for b in report["boots"]}),6)
        for name in CELLS:
            boots = [b for b in report["boots"] if b["name"]==name]
            self.assertEqual([b["sequence"] for b in boots],[1,2,3])
            self.assertEqual([b["package"] for b in boots],[PREVIOUS,report["current"],PREVIOUS])
            self.assertEqual([b["terminated"] for b in boots],[1,2,3])
