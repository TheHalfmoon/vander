"""Loopback HTTP, real Linux PTY, SQLite and unprivileged bubblewrap."""
import os
import sys
import time
import unittest

from clients.vander import APIError, Client
from . import test_pty
from .policy import Limits


@unittest.skipUnless(sys.platform == "linux" and os.geteuid() != 0, "unprivileged Linux")
class TerminalInput(unittest.TestCase):
    def setUp(self):
        test_pty.Terminal.setUp(self)
        self.now = 1800000000
        if self._testMethodName != "test_wall_clock_retirement":
            self.service.clock = lambda: self.now
        self.service.limits = Limits(seconds=8, retention=60)
        issued = self.owner.issue("demo", "demo-task")
        self.key_id = issued["id"]
        self.client = Client(issued["token"], self.url)
        self.peer = Client(self.owner.issue("demo", "demo-task")["token"], self.url)
        self.box = self.peer.create("demo-task", 3000)["resource"]
        self.addCleanup(self.peer.stop, self.box)

    def start(self, seconds=8):
        return self.client.start(self.box, ["pty-demo", "live"], seconds)["id"]

    def denied(self, status, call, *args, **kwargs):
        with self.assertRaises(APIError) as error:
            call(*args, **kwargs)
        self.assertEqual(error.exception.status, status, error.exception)

    def cleared(self):
        with self.service.tx() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM terminal_inputs").fetchone()[0], 0)

    def test_live_resize_reconnect_and_expiry(self):
        c = self.client
        oid = self.start()
        stream = c.events(oid)
        self.assertEqual(next(stream)["data"], "tty ready\n")
        self.assertIn("choose", next(stream)["data"])
        self.assertEqual(c.terminal(oid, rows=37, cols=103), dict(id=oid, seq=1))
        size = next(stream)
        self.assertEqual(size["data"], "size 37x103\n")
        stream.close()
        ack = c.terminal(oid, input="sum", key="first")
        self.assertEqual(c.terminal(oid, input="sum", key="first"), ack)
        self.denied(409, c.terminal, oid, input="count", key="first")
        stream = c.events(oid, after=size["seq"])
        self.assertEqual(next(stream)["seq"], size["seq"]+1)
        self.assertEqual(next(stream)["data"], "21\n")
        c.terminal(oid, input="count")
        c.terminal(oid, input="quit")
        tail = list(stream)
        self.assertEqual([x["data"] for x in tail if x["data"] and "choose" not in x["data"]],
                         ["3\n", "closed\n"])
        self.assertEqual(tail[-1]["exit_code"], 0)
        self.assertEqual(list(c.events(oid, after=5)), tail)
        self.denied(409, c.terminal, oid, input="sum")
        self.assertEqual(len(c.samples(self.box)["items"]), 1)
        self.cleared()
        self.now += 72
        self.service.sweep()
        self.denied(410, list, c.events(oid))
        self.assertEqual(c.poll(oid)["status"], "succeeded")

    def test_bounds_and_session_identity(self):
        oid = self.start()
        c = self.client
        self.denied(403, self.peer.terminal, oid, input="quit")
        self.denied(403, list, self.peer.events(oid))
        for event in ({"input": "sum\nquit"}, {"input": "size"}, {"input": "sh"},
                      {"rows": 0, "cols": 80}, {"rows": True, "cols": 1},
                      {"rows": 1, "cols": 501}, {"rows": 1, "cols": 1, "input": "quit"}):
            self.denied(400, c.request, "POST", f"/operations/{oid}/terminal", body=event)
        for index in range(16):
            c.terminal(oid, rows=10+index, cols=40)
        self.denied(422, c.terminal, oid, rows=10, cols=40)
        for _ in range(7):
            c.terminal(oid, input="count")
        self.denied(422, c.terminal, oid, input="sum")
        self.assertEqual(c.terminal(oid, input="quit")["seq"], 24)
        frames = list(c.events(oid))
        self.assertEqual(frames[-1]["exit_code"], 0)
        self.assertEqual([f["data"] for f in frames if f["data"].startswith("size")],
                         [f"size {10+i}x40\n" for i in range(16)])
        self.cleared()

    def test_cancel_and_timeout(self):
        c = self.client
        oid = self.start()
        stream = c.events(oid)
        next(stream)
        c.cancel(oid)
        self.assertEqual(list(stream)[-1]["channel"], "cancelled")
        self.denied(409, c.terminal, oid, input="sum")
        oid = self.start(1)
        frames = list(c.events(oid))
        self.assertEqual((frames[-1]["channel"], frames[-1]["exit_code"]), ("timeout", 124))
        self.cleared()

    @unittest.skipUnless(os.getenv("VANDER_PTY_EXPIRY") == "1", "real retention clock")
    def test_wall_clock_retirement(self):
        c = self.client
        with c.sandbox(task="demo-task", budget_u=3000) as box:
            oid = c.start(box, ["pty-demo", "live"], 2)["id"]
            c.terminal(oid, input="quit")
            rows = list(c.events(oid))
            self.assertEqual(rows[-1]["exit_code"], 0)
            with self.service.tx() as db:
                deadline = db.execute("SELECT deadline FROM jobs WHERE id=?", (oid,)).fetchone()[0]
            time.sleep(max(0, deadline+55-time.time()))
            self.assertEqual(list(c.events(oid, after=1)), rows[1:])
            time.sleep(max(0, deadline+61-time.time()))
            self.service.sweep()
            self.denied(410, list, c.events(oid, after=1))
        self.assertEqual(c.usage(box)["held_u"], 0)

    def test_revocation(self):
        oid = self.start()
        stream = self.client.events(oid)
        next(stream)
        next(stream)
        self.owner.revoke(self.key_id)
        self.denied(401, self.client.terminal, oid, input="sum")
        self.denied(401, list, self.client.events(oid))
        with self.assertRaises(ConnectionError):
            list(stream)
        until = time.monotonic()+3
        while self.peer.poll(oid)["status"] == "pending" and time.monotonic() < until:
            time.sleep(.04)
        self.assertEqual(self.peer.poll(oid)["status"], "failed")
        self.cleared()

    def test_external_and_scope_rejected(self):
        self.assertIs(self.client.system()['live_terminal'], True)
        limited = Client(self.owner.issue("demo", "demo-task", scopes=["run", "files"])["token"],
                         self.url)
        self.denied(403, limited.start, self.box, ["pty-demo", "live"], revision=1)
        self.service.external_workers = True
        self.assertIs(self.client.system()['live_terminal'], False)
        self.denied(422, self.start)
        with self.service.tx() as db:
            self.assertFalse(db.execute("SELECT 1 FROM jobs").fetchone())
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='terminal_inputs'").fetchone())
