"""Live unprivileged loopback SDK and worker. Requires bubblewrap, no external database."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from clients.vander import APIError, Client
from .__main__ import Server
from .policy import Limits
from .service import Service
from .store import uid


@unittest.skipUnless(sys.platform == "linux" and os.geteuid() != 0, "unprivileged Linux")
class Terminal(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.service = Service(Path(directory.name)/"db", uid(), mode="linux-dev",
                               limits=Limits(retention=60))
        server = Server(self.service, 0)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.owner = Client(self.service.owner, self.url)
        self.client = Client(self.owner.issue("demo", "demo-task", ttl_s=300)["token"], self.url)

    def test_replay(self):
        c = self.client
        with c.sandbox(task="demo-task", budget_u=3000) as box:
            op = c.start(box, ["pty-demo", "sum", "count"])
            rows = list(c.events(op["id"]))
            self.assertEqual(rows[-1]["exit_code"], 0)
            self.assertEqual(rows[2]["data"], "21\n")
            self.assertEqual(rows[4]["data"], "3\n")
            self.assertEqual(list(c.events(op["id"], after=2)), rows[2:])
            self.assertEqual(list(c.run(box, ["pty-demo", "wait"], 1))[-1]["exit_code"], 124)
            op2 = c.start(box, ["pty-demo", "wait"], 3)
            events = c.events(op2["id"])
            self.assertEqual(next(events)["data"], "tty ready\n")
            c.cancel(op2["id"])
            self.assertEqual(list(events)[-1]["channel"], "cancelled")
            self.assertEqual(len(c.samples(box)["items"]), 2)
        self.assertEqual(c.usage(box)["held_u"], 0)

    def test_scope_and_cleanup(self):
        c = self.client
        limited = Client(self.owner.issue("demo", "demo-task", scopes=["run","read"])["token"], self.url)
        with c.sandbox(task="demo-task", budget_u=3000) as box:
            with self.assertRaises(APIError) as denied:
                limited.start(box, ["pty-demo", "count"])
            self.assertEqual(denied.exception.status, 403)
            self.assertEqual(c.samples(box)["items"], [])
            op = c.start(box, ["pty-demo", "sum"])
            self.assertEqual(list(c.events(op["id"]))[-1]["exit_code"], 0)
            with self.assertRaises(APIError) as denied:
                list(limited.events(op["id"]))
            self.assertEqual(denied.exception.status, 403)
        with self.assertRaises(APIError) as deleted:
            list(c.events(op["id"], after=1))
        self.assertEqual(deleted.exception.status, 410)

    @unittest.skipUnless(os.getenv("VANDER_PTY_EXPIRY") == "1", "real 60 s retention clock")
    def test_expiry(self):
        c = self.client
        with c.sandbox(task="demo-task", budget_u=3000) as box:
            op = c.start(box, ["pty-demo", "count"], 1)
            rows = list(c.events(op["id"]))
            self.assertEqual(rows[-1]["exit_code"], 0)
            self.assertEqual(list(c.events(op["id"], after=1)), rows[1:])
            with self.service.tx() as db:
                deadline = db.execute("SELECT deadline FROM jobs WHERE id=?", (op["id"],)).fetchone()["deadline"]
            time.sleep(max(0, deadline+55-time.time()))
            self.assertEqual(list(c.events(op["id"], after=1)), rows[1:])
            time.sleep(max(0, deadline+61-time.time()))
            self.service.sweep()
            self.assertEqual(c.inspect(box)["state"], "READY")
            with self.assertRaises(APIError) as failure:
                list(c.events(op["id"], after=1))
            self.assertEqual((failure.exception.status, failure.exception.code), (410, "GONE"))
            self.assertEqual(c.poll(op["id"])["status"], "succeeded")
