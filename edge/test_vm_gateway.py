"""Real local MicroVM control and two loopback listeners. No guest network."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
import tempfile
from threading import Event, Thread
import unittest

from clients.vander import Client, APIError
from control.__main__ import Server
from control.evidence import verify
from control.store import uid
from .gateway import Gateway, request


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_CELL_ASSETS"),
                     "requires explicitly provisioned KVM fixture")
class VMGateway(unittest.TestCase):
    def test_revoke_connected(self):
        from control.microvm import MicroVM
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        vm = MicroVM(root/"cell", uid(), mode="firecracker-dev", assets=os.environ["VANDER_CELL_ASSETS"])
        self.addCleanup(vm.close)
        signing = os.urandom(32)
        server = Server(vm, statement_key=signing)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        origin = "http://127.0.0.1:" + str(server.server_port)
        owner = Client(vm.owner, origin)
        operator = Client(owner.issue("demo", "demo-task")["token"], origin)
        credential = owner.issue("demo", "demo-task", scopes=["files", "read"])
        viewer_client = Client(credential["token"], origin)
        started, release = Event(), Event()
        payload = b"synthetic cell preview"
        reads = []

        def produce(key):
            reads.append(key)
            if len(reads) == 2:
                started.set()
                release.wait(3)
            return payload

        with operator.sandbox(task="demo-task", template="summary-v1", budget_u=1000, ttl_s=45) as box:
            self.assertEqual(viewer_client.inspect(box)["state"], "READY")
            self.assertGreater(operator.samples(box)["items"][-1]["pids"], 0)
            with Gateway(vm, root/"edge").serve(produce) as gateway:
                workload, viewer = gateway.enroll(vm.owner, box, credential["id"])
                path = "/" + workload.key()

                def grant():
                    status, body, _ = request(gateway.viewer, "POST", path, viewer)
                    self.assertEqual(status, 201)
                    return body.decode()

                def get(token):
                    return request(gateway.viewer, "GET", path, viewer, token)[:2]

                token = grant()
                self.assertEqual(get(token), (200, payload))
                self.assertEqual(get(token), (404, b""))
                with ThreadPoolExecutor(1) as pool:
                    inflight = pool.submit(get, grant())
                    try:
                        self.assertTrue(started.wait(2))
                        owner.revoke(credential["id"])
                    finally:
                        release.set()
                    self.assertEqual(inflight.result(), (404, b""))
                with self.assertRaises(APIError) as error:
                    viewer_client.inspect(box)
                self.assertEqual(error.exception.status, 401)
                self.assertEqual(request(gateway.viewer, "POST", path, viewer)[0], 404)
                self.assertEqual(reads, [workload.key()]*2)
                self.assertEqual(gateway.db.execute("SELECT used FROM transfers").fetchone()[0], len(payload))
                self.assertEqual(operator.inspect(box)["state"], "READY")
        statement = owner.request("GET", "/tasks/demo-task/statement")
        verify(statement, "demo-task", signing)
        last = statement["data"]["meter"][-1]
        self.assertEqual((last["action"], last["pids"]), ("stop", 0))
        self.assertEqual(operator.usage(box)["held_u"], 0)
