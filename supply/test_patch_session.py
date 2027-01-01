from contextlib import closing, ExitStack
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from . import patch_session as patch, readiness


class Patch(unittest.TestCase):
    def test_time(self):
        clock = Ed25519PrivateKey.generate()
        source = lambda p,n:(9,clock.sign(patch.tick(p,n,9)))
        stamp = patch._stamp("a",source,clock.public_key(),8)
        with self.assertRaises(PermissionError):
            patch._stamp("a",source,clock.public_key(),9)
        with self.assertRaises(InvalidSignature):
            patch._stamp("a",lambda p,n:(9,bytes.fromhex(stamp["signature"])),clock.public_key(),8)

    @unittest.skipUnless(sys.platform=="linux" and os.getenv("VANDER_FLEET_PREVIOUS"),"private Linux KVM")
    def test_live(self):
        from runtime.fleet_install import exercise
        from control import incidents
        from control.microvm import MicroVM
        from control.store import uid
        assets = Path(os.environ["VANDER_CELL_ASSETS"])
        clock,reviewer,approval = [Ed25519PrivateKey.generate() for _ in range(3)]
        start = time.time_ns()
        with tempfile.TemporaryDirectory(dir="/tmp") as root, ExitStack() as stack:
            owner = uid()
            vm = stack.enter_context(closing(MicroVM(Path(root)/"incident",owner,
                                           mode="firecracker-dev",assets=assets)))
            token = vm.request("POST","/v1/keys",owner,dict(task="demo-task",project="demo",
                scopes=["read","run","files","stop"],ttl_s=600),uid())[1]["token"]
            bid = vm.request("POST","/v1/sandboxes",token,dict(task="demo-task",template="summary-v1",
                    budget_u=1000,ttl_s=45),uid())[1]["resource"]
            def wait(state):
                deadline = time.monotonic()+15
                while time.monotonic()<deadline:
                    with vm.tx() as db:
                        if db.execute("SELECT state FROM boxes WHERE id=?",(bid,)).fetchone()[0]==state:
                            return
                    time.sleep(.05)
                self.fail(state)
            wait("READY")
            case = incidents.report(vm,owner,"task","demo-task","emergency")
            incidents.suspend(vm,owner,case)
            wait("TERMINATED")
            incidents.confirm(vm,owner,case)
            incidents.configure_reviewer(vm,reviewer.public_key().public_bytes_raw())
            incidents.reinstate(vm,owner,case,reviewer.sign(incidents.appeal_request(vm,owner,case)))
            def source(p,n):
                at = time.time_ns()
                return at,clock.sign(patch.tick(p,n,at))
            reports = []
            def observe(fleet):
                report = patch.capture(fleet,vm,case,advisory="LOCAL-STATEMENT-503",component="Vander-Control-Wire",
                    due_ns=start+300*10**9,source=source,clock_key=clock.public_key(),
                    last_time=start,reviewer_key=reviewer.public_key())
                with self.assertRaisesRegex(PermissionError,"unreviewed change"):
                    patch.verify_change(fleet,report["installed"],report["active"],
                                        report["advisory"],report["component"])
                raw = readiness.message(report)
                sig = approval.sign(raw)
                self.assertTrue(readiness.verify(report,sig,approval.public_key(),readiness.digest(raw)))
                self.assertEqual(report["production"],"HOLD")
                self.assertEqual(report["alerts"],["patched build rolled back"])
                with self.assertRaises(PermissionError):
                    readiness.verify(dict(report,production="GO"),sig,approval.public_key(),readiness.digest(raw))
                reports.append(report)
            with tempfile.TemporaryDirectory(dir="/tmp") as stage:
                result = exercise(Path(stage),assets,Path(os.environ["VANDER_FLEET_PREVIOUS"]),observe=observe)
            self.assertEqual(reports[0]["installed"],result["current"])
            self.assertEqual(reports[0]["active"],result["previous"])
