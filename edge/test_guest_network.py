import json
import os
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from clients.vander import Client
from control.__main__ import Server
from control.policy import Limits
from control.store import uid
from .guest_network import GuestNetworks


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_CELL_ASSETS"),
                     "requires explicitly provisioned KVM fixture")
class LiveNetwork(unittest.TestCase):
    def setUp(self):
        from control.microvm import MicroVM
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)
        self.vm = MicroVM(path/"vm", uid(), mode="firecracker-dev", limits=Limits(2, 2),
                          assets=os.environ["VANDER_CELL_ASSETS"])
        self.addCleanup(self.vm.close)
        server = Server(self.vm, 0)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.url = "http://127.0.0.1:" + str(server.server_port)
        self.owner = Client(self.vm.owner, self.url)
        self.edge = GuestNetworks(self.vm, path/"edge")
        self.addCleanup(self.edge.db.close)

    def check_closed(self, lease):
        self.assertTrue(lease.closed.wait(4))
        self.assertIsNotNone(lease._net.process.poll())
        self.assertFalse(lease._net.worker.is_alive())
        self.assertEqual(lease._net.channel.fileno(), -1)
        with self.assertRaises(PermissionError):
            lease.fetch()

    def _audit_fault(self, rollback):
        from unittest.mock import patch
        key = self.owner.issue("demo", "demo-task")
        client = Client(key["token"], self.url)
        ticket = client.create("demo-task", 1200)
        client.wait(ticket)
        with self.edge.attach(self.vm.owner, ticket["resource"], key["id"]) as lease:
            if rollback:
                lease.configure(True)
                lease.configure(False)
            audit = self.edge._audit
            def fail(w, event, allowed):
                if event == ("policy-rollback" if rollback else "policy-enable"):
                    raise OSError("audit unavailable")
                return audit(w,event,allowed)
            with patch.object(self.edge,"_audit",side_effect=fail), self.assertRaises(OSError):
                lease.rollback() if rollback else lease.configure(True)
            with self.assertRaises(PermissionError):
                lease.fetch()
            self.check_closed(lease)

    def test_enable_fault(self):
        self._audit_fault(False)

    def test_rollback_fault(self):
        self._audit_fault(True)

    def test_revoke(self):
        key = self.owner.issue("demo", "demo-task")
        replacement = self.owner.issue("demo", "demo-task")
        client = Client(key["token"], self.url)
        operator = Client(replacement["token"], self.url)
        ticket = client.create("demo-task", 1200)
        client.wait(ticket)
        box = ticket["resource"]
        with self.edge.attach(self.vm.owner, box, key["id"]) as lease:
            lease.configure(True)
            self.assertEqual(lease.fetch(), b"synthetic package")
            self.owner.revoke(key["id"])
            with self.assertRaises(PermissionError):
                lease.fetch()
            self.check_closed(lease)
        until = time.monotonic() + 8
        while operator.inspect(box)["state"] != "TERMINATED" and time.monotonic() < until:
            time.sleep(.1)
        self.assertEqual(operator.inspect(box)["state"], "TERMINATED")

    def test_fork(self):
        scopes = ["files", "read", "run", "stop", "fork"]
        key = self.owner.issue("demo", "demo-task", scopes=scopes)
        other = self.owner.issue("demo", "demo-task", scopes=scopes)
        client = Client(key["token"], self.url)
        spec = dict(task="demo-task", budget_u=1500, ttl_s=45, template="summary-v1")

        def bind(box, credential=key):
            return self.edge.attach(self.vm.owner, box, credential["id"])

        with client.sandbox(**spec) as parent:
            with self.assertRaises(PermissionError), bind(parent, other):
                self.fail()
            with bind(parent) as first:
                with self.assertRaises(PermissionError), bind(parent):
                    self.fail()
                with self.assertRaises(PermissionError):
                    first.fetch()
                first.configure(True)
                first.configure(False)
                with self.assertRaises(PermissionError):
                    first.fetch()
                first.rollback()
                payload = first.fetch()
                self.assertEqual(payload, b"synthetic package")
                client.write(parent, "data.json", json.dumps(list(payload)), revision=first.workload.epoch)
                client.pause(parent)
                self.check_closed(first)
            with self.assertRaises(PermissionError), bind(parent):
                self.fail()
            ticket = client.mutate(parent, "fork", spec)
            child = ticket["resource"]
            try:
                client.wait(ticket)
                client.resume(parent)
                with bind(parent) as a, bind(child) as b:
                    self.assertNotEqual(a.namespace, b.namespace)
                    self.assertGreater(a.workload.epoch, first.workload.epoch)
                    a.configure(True)
                    with self.assertRaises(PermissionError):
                        b.fetch()
                    b.configure(True)
                    with ThreadPoolExecutor(4) as pool:
                        self.assertEqual(list(pool.map(lambda lease: lease.fetch(), [a, b]*4)), [payload]*8)
                    client.stop(child)
                    self.check_closed(b)
                    self.assertEqual(a.fetch(), payload)
            finally:
                if client.inspect(child)["state"] != "TERMINATED":
                    client.stop(child)
            self.check_closed(a)
            result = json.loads(list(client.run(parent, ["json-summary", "data.json"]))[0]["data"])
            self.assertEqual(result["sum"], sum(payload))
        self.assertFalse(self.edge.active)
        self.assertEqual(self.edge.db.execute("SELECT used FROM transfers").fetchall(), [(10*len(payload),)])
        self.assertEqual(self.edge.db.execute("SELECT COUNT(*) FROM audit WHERE event LIKE 'netns-close-%'").fetchone(), (3,))
