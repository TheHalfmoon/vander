"""Opt-in two-controller KVM regression, private SQLite and encrypted snapshot vault."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
import shutil
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from clients.vander import APIError, Client
from .__main__ import Server
from .store import uid
from .evidence import archive


@unittest.skipUnless(os.getenv("VANDER_CELL_ASSETS"), "trusted Linux KVM assets")
class Sleep(unittest.TestCase):
    @contextmanager
    def controller(self):
        from .sleep import DurableVM
        service = DurableVM(self.path,self.owner,mode="firecracker-dev",assets=os.environ["VANDER_CELL_ASSETS"],
                            custody=getattr(self,'custody',None))
        service.idle, service.auto_wake = 2, True
        try:
            with Server(service, 0) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    yield service, "http://127.0.0.1:"+str(server.server_port)
                finally:
                    server.shutdown()
                    thread.join()
        finally:
            service.close()

    def test_registration_loss(self):
        from . import incidents
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path,self.owner = root/"controller",uid()
        with self.controller() as (vm,endpoint):
            c = Client(Client(self.owner,endpoint).issue("demo","demo-task")["token"],endpoint)
            box = c.wait(c.create("demo-task",1000))["resource"]
            register = vm.vault.register
            captured = []
            def lost(sid,key,binding,expires,size):
                register(sid,key,binding,expires,size)
                captured.append((sid,binding))
                case = incidents.report(vm,self.owner,"task","demo-task","emergency")
                incidents.suspend(vm,self.owner,case)
                captured.append(case)
                raise RuntimeError("lost registration acknowledgement")
            with patch.object(vm.vault,"register",side_effect=lost), self.assertRaises(APIError):
                c.pause(box)
            (sid,binding),case = captured
            deadline = time.monotonic()+10
            while time.monotonic()<deadline:
                with vm.tx() as db:
                    if db.execute("SELECT state FROM boxes WHERE id=?",(box,)).fetchone()[0]=="TERMINATED":
                        break
                time.sleep(.05)
            incidents.confirm(vm,self.owner,case)
            self.assertFalse((vm.directory/(sid+".sleep")).exists())
            with self.assertRaises(PermissionError):
                vm.vault.authorize(sid,binding,int(vm.clock()))

    def test_incident(self):
        from . import incidents
        from .store import Problem
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path,self.owner = root/"controller",uid()
        with self.controller() as (vm,endpoint):
            c = Client(Client(self.owner,endpoint).issue("demo","demo-task")["token"],endpoint)
            box = c.wait(c.create("demo-task",1000))["resource"]
            c.pause(box)
            with vm.tx() as db:
                sid = db.execute("SELECT sid FROM frozen WHERE box=?",(box,)).fetchone()[0]
            case = incidents.report(vm,self.owner,"task","demo-task","emergency")
            reviewer = Ed25519PrivateKey.generate()
            incidents.configure_reviewer(vm,reviewer.public_key().public_bytes_raw())
            request = incidents.escalation_request(vm,self.owner,case)
            issued = json.loads(request)["issued"]
            with self.assertRaises(Problem):
                incidents.suspend(vm,self.owner,case,escalation=(issued,reviewer.sign(request+b"!")))
            incidents.suspend(vm,self.owner,case,escalation=(issued,reviewer.sign(request)))
            self.assertEqual(incidents.inspect(vm,self.owner,case)["history"][1]["action"],"incident-escalated")
            with self.assertRaises(APIError):
                c.resume(box)
        with self.controller() as (vm,endpoint):
            vm.sweep()
            incidents.confirm(vm,self.owner,case)
            self.assertFalse((vm.directory/(sid+".sleep")).exists())
            self.assertEqual(incidents.inspect(vm,self.owner,case)["sessions"][0]["proof"],"guardian")
            key = Ed25519PrivateKey.generate()
            incidents.configure_reviewer(vm,key.public_key().public_bytes_raw())
            with self.assertRaises(Problem):
                incidents.reinstate(vm,self.owner,case)
            proof = key.sign(incidents.appeal_request(vm,self.owner,case))
            incidents.reinstate(vm,self.owner,case,proof)
            c = Client(c._key,endpoint)
            self.assertEqual(c.usage(box)["held_u"],0)
            fresh = c.wait(c.create("demo-task",1000))["resource"]
            c.stop(fresh)

    def test_split_restart(self):
        from .custody import enroll
        from .sleep import DurableVM
        from .store import Problem
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        keys, witness = root/"keys",root/"witness"
        for path in (keys,witness):
            path.mkdir(mode=0o700)
        identity = enroll(keys,witness)
        self.custody = (keys,witness,identity,None)
        self.path,self.owner = root/"controller",uid()
        with self.controller() as (service,endpoint):
            c = Client(Client(self.owner,endpoint).issue("demo","demo-task")["token"],endpoint)
            box = c.wait(c.create("demo-task",1000))["resource"]
            c.write(box,"data.json","[9,8]")
            expected = list(c.run(box,["json-summary","data.json"]))[0]["data"]
            c.pause(box)
            with service.tx() as db:
                row = db.execute("SELECT * FROM frozen").fetchone()
            blob = service.directory/(row["sid"]+".sleep")
            stale = [self.path,blob,keys/"keys.sqlite",witness/"witness.sqlite"]
        copies = []
        for index, original in enumerate(stale):
            copies.append(root/str(index))
            shutil.copyfile(original,copies[-1])
        config=dict(mode="firecracker-dev",assets=os.environ["VANDER_CELL_ASSETS"])
        with self.assertRaises(Problem):
            DurableVM(self.path,self.owner,**config)
        with self.assertRaises(PermissionError):
            DurableVM(root/"different",self.owner,custody=self.custody,**config)
        with self.controller() as (service,endpoint):
            client = Client(c._key,endpoint)
            client.resume(box)
            self.assertEqual(list(client.run(box,["last-result"]))[0]["data"],expected)
            client.stop(box)
            self.assertEqual(client.usage(box)["held_u"],0)
            head = service.vault.checkpoint()
        for copy,original in zip(copies,stale):
            shutil.copyfile(copy,original)
            original.chmod(0o600)
        with self.assertRaisesRegex(PermissionError,"prefix"):
            DurableVM(self.path,self.owner,custody=(keys,witness,identity,head),**config)

    def test_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.path, self.owner = Path(tmp)/"service",uid()
            task = "demo-task"
            with self.controller() as (s,endpoint):
                key = Client(self.owner,endpoint).issue("demo",task)["token"]
                c = Client(key,endpoint)
                box = c.wait(c.create(task,1000))["resource"]
                second = int(time.time())
                with patch.object(s, 'clock', return_value=second+.99):
                    self.assertEqual(s.protect(self.owner,task,box,1), second+2)
                s.protect(self.owner,task,box,10)
                c.write(box,"data.json","[20,-5]")
                before = json.loads(list(c.run(box,["json-summary","data.json"]))[0]["data"])
                with patch("lab.portable.fits",return_value=False), self.assertRaisesRegex(RuntimeError,"SNAPSHOT_SPACE"):
                    c.pause(box)
                with patch("lab.portable.save",side_effect=OSError(28,"disk full")), self.assertRaisesRegex(
                        RuntimeError,"SNAPSHOT_SPACE"):
                    c.pause(box)
                time.sleep(3)
                self.assertEqual(c.inspect(box)["state"],"READY")
                s.protect(self.owner,task,box,0)
                until = time.monotonic()+12
                while time.monotonic()<until and c.inspect(box)["state"]!="PAUSED":
                    time.sleep(.1)
                self.assertEqual(c.inspect(box)["state"],"PAUSED")
                self.assertEqual(c.usage(box)["held_u"],600)
                with s.tx() as db:
                    row = db.execute("SELECT * FROM frozen").fetchone()
                path = s.directory/(row["sid"]+".sleep")
                self.assertEqual(path.stat().st_size,row["size"])
            previous = self.path.with_name("detached")
            shutil.copyfile(self.path,previous)
            old_bytes = previous.with_suffix(".encrypted")
            shutil.copyfile(path,old_bytes)
            with self.controller() as (s,endpoint):
                c = Client(key,endpoint)
                self.assertEqual(c.inspect(box)["state"],"PAUSED")
                # Lose the first wake after a durable claim. Preserve the same
                # generation for an authorized retry only after fencing.
                with patch("lab.portable.restore",side_effect=OSError("interrupted")):
                    with self.assertRaisesRegex(RuntimeError,"WAKE_FAILED"):
                        c.wait(c.start(box,["last-result"],2))
                until = time.monotonic()+6
                while box in s.threads and time.monotonic()<until:
                    time.sleep(.05)
                self.assertTrue(path.exists())
                rev = c.inspect(box)["revision"]
                def competing(_):
                    try:
                        return Client(key,endpoint).request("POST","/sandboxes/"+box+"/commands",
                            body=dict(argv=["last-result"],timeout_s=2),key=uid(),revision=rev)
                    except APIError as error:
                        self.assertIn(error.status,(409,412))
                with ThreadPoolExecutor(4) as pool:
                    ops = list(pool.map(competing,range(4)))
                winners = [op for op in ops if op]
                self.assertEqual(len(winners),1)
                c.wait(winners[0])
                after = json.loads(list(c.run(box,["last-result"]))[0]["data"])
                self.assertEqual(before,after)
                self.assertFalse(path.exists())
                with self.assertRaises(PermissionError):
                    s.vault.authorize(row["sid"],row["binding"],int(time.time()))
                c.stop(box)
                with s.tx() as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM audit WHERE action='restored'").fetchone()[0],1)
                    rows = db.execute("SELECT * FROM vm_samples ORDER BY n").fetchall()
                    idx = next(i for i,r in enumerate(rows) if r["action"]=="restart")
                    a,b = rows[idx-1:idx+1]
                    dt = b["elapsed"]-a["elapsed"]
                    self.assertEqual(b["ram"]-a["ram"],256*dt)
                    self.assertEqual(b["storage"]-a["storage"],((row["size"]+1048575)//1048576)*dt)
                    self.assertEqual(rows[-1]["storage"],b["storage"])
                report = c.usage(box)
                self.assertEqual(report["held_u"],0)
                self.assertGreater(report["stored_mib_us"],0)
                self.assertEqual(archive(s,task,os.urandom(32))["net_u"],report["spent_u"])
            # Simulate restoring just a stale controller backup and ciphertext.
            # The current vault and controller fencing evidence must win.
            shutil.copyfile(previous,self.path)
            shutil.copyfile(old_bytes,path)
            with self.controller() as (s,endpoint):
                self.assertFalse(path.exists())
                with self.assertRaises(PermissionError):
                    s.vault.authorize(row["sid"],row["binding"],int(time.time()))
                with s.tx() as db:
                    self.assertFalse(db.execute("SELECT 1 FROM audit WHERE action='restored'").fetchone())
