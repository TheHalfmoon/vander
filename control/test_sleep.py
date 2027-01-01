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

from clients.vander import Client
from .__main__ import Server
from .store import uid
from .evidence import archive


@unittest.skipUnless(os.getenv("VANDER_CELL_ASSETS"), "trusted Linux KVM assets")
class Sleep(unittest.TestCase):
    @contextmanager
    def controller(self):
        from .sleep import DurableVM
        service = DurableVM(self.path,self.owner,mode="firecracker-dev",assets=os.environ["VANDER_CELL_ASSETS"])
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

    def test_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.path, self.owner = Path(tmp)/"service",uid()
            task = "demo-task"
            with self.controller() as (s,endpoint):
                key = Client(self.owner,endpoint).issue("demo",task)["token"]
                c = Client(key,endpoint)
                box = c.wait(c.create(task,1000))["resource"]
                s.protect(self.owner,task,box,7)
                c.write(box,"data.json","[20,-5]")
                before = json.loads(list(c.run(box,["json-summary","data.json"]))[0]["data"])
                with patch("lab.portable.fits",return_value=False), self.assertRaisesRegex(RuntimeError,"SNAPSHOT_SPACE"):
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
                replay = uid()
                rev = c.inspect(box)["revision"]
                def command(_):
                    return Client(key,endpoint).request("POST","/sandboxes/"+box+"/commands",
                        body=dict(argv=["last-result"],timeout_s=2),key=replay,revision=rev)
                with ThreadPoolExecutor(3) as pool:
                    ops = list(pool.map(command,range(3)))
                self.assertEqual(ops,[ops[0]]*3)
                c.wait(ops[0])
                after = json.loads(list(c.run(box,["last-result"]))[0]["data"])
                self.assertEqual(before,after)
                self.assertFalse(path.exists())
                with self.assertRaises(PermissionError):
                    s.vault.authorize(row["sid"],row["binding"],int(time.time()))
                c.stop(box)
                with s.tx() as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM audit WHERE action='restored'").fetchone()[0],1)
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
