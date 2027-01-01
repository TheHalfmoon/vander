"""Linux private broker tests plus an opt-in live development cell."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from clients.vander import Client
from control import jobs
from control.__main__ import Server
from control.service import Service
from control.store import uid
from .gateway import Gateway, demo
from .stream import Preview, FRAME, TTL, _prove


@unittest.skipUnless(sys.platform == "linux" and Path("/usr/bin/bwrap").exists(), "requires Linux Bubblewrap")
class Stream(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.path = root/"edge"
        self.tick = 0
        self.s = Service(root/"sim", uid(), clock=lambda: 1800000000)
        self.key, self.box = demo(self.s)
        self.g = Gateway(self.s, self.path, lambda: self.tick)
        self.addCleanup(self.g.db.close)
        self.op = uid()
        self.payload = "committed output " + uid()
        with self.s.tx() as db:
            db.execute("INSERT INTO operations VALUES(?,?,'commands','[]')", (self.op, self.box))
            db.execute("INSERT INTO jobs VALUES(?,?,?,NULL,'succeeded',NULL,?,NULL)",
                       (self.op, self.box, self.key["id"], 1800000300))
            jobs.append(db, self.op, "stdout", self.payload)
            jobs.append(db, self.op, "exit", "", 0)

    def stream(self):
        self.w, self.viewer = self.g.enroll(self.s.owner, self.box, self.key["id"])
        return Preview(self.g, self.w, self.viewer, self.op)

    def clean(self):
        self.assertFalse(self.g.tokens)
        self.assertFalse(self.g.sessions)

    def test_delivery(self):
        with patch("edge.stream._prove", wraps=_prove) as proof:
            with self.stream() as flow:
                self.assertEqual(b"".join(flow), self.payload.encode())
        self.clean()
        token = proof.call_args.args[0]
        for secret in (self.payload, self.viewer, token, self.s.owner, self.key["token"]):
            self.assertNotIn(secret.encode(), self.path.read_bytes())
        with self.assertRaises(PermissionError), Preview(self.g, self.w, self.viewer, self.op):
            self.fail()
        self.assertEqual(self.g.db.execute("SELECT used FROM transfers").fetchone()[0], len(self.payload))

    def test_exclusive_session(self):
        flow = self.stream()
        code, _ = self.g.exchange("POST", "/" + self.w.key(), self.viewer, "")
        self.assertEqual(code, 201)
        with flow:
            self.assertFalse(self.g.tokens)
            with self.assertRaises(PermissionError), Preview(self.g, self.w, self.viewer, self.op):
                self.fail()
            self.assertEqual(b"".join(flow), self.payload.encode())
        self.clean()

    def test_cross_box_operation(self):
        other = demo(self.s)[1]
        with self.s.tx() as db:
            db.execute("UPDATE operations SET box=? WHERE id=?", (other, self.op))
            db.execute("UPDATE jobs SET box=? WHERE id=?", (other, self.op))
        with patch("edge.stream._prove") as broker, self.assertRaises(PermissionError), self.stream():
            self.fail()
        broker.assert_not_called()
        self.clean()

    def test_disconnect_cancel(self):
        with self.assertRaises(BrokenPipeError), self.stream() as flow:
            next(flow)
            raise BrokenPipeError()
        self.clean()
        with self.stream() as flow:
            next(flow)
            flow.cancel()
            self.assertEqual(list(flow), [])
        self.clean()
        self.assertEqual(list(self.g.db.execute(
            "SELECT event FROM audit WHERE event IN ('stream-cancel','stream-disconnect') ORDER BY id")),
            [("stream-disconnect",), ("stream-cancel",)])

    def test_expire_and_revoke(self):
        with self.stream() as flow:
            next(flow)
            self.tick += TTL
            with self.assertRaises(PermissionError):
                next(flow)
        self.clean()
        with self.stream() as flow:
            next(flow)
            self.g.revoke(self.w)
            with self.assertRaises(PermissionError):
                next(flow)
        self.clean()

    def test_broker_failure(self):
        for response in (False, TimeoutError()):
            with patch("edge.stream._prove", side_effect=[response]), self.assertRaises(
                    (PermissionError, TimeoutError)), self.stream():
                self.fail()
            self.clean()

    def test_revoke_during_broker(self):
        def revoke(token, challenge):
            self.g.revoke(self.w)
            return _prove(token, challenge)
        with patch("edge.stream._prove", revoke), self.assertRaises(PermissionError), self.stream():
            self.fail()
        self.clean()

    def test_audit_failure(self):
        with self.assertRaises(sqlite3.IntegrityError), self.stream() as flow:
            self.g.db.execute("""CREATE TRIGGER fail BEFORE INSERT ON audit WHEN NEW.event='stream-frame'
                              BEGIN SELECT RAISE(ABORT,'offline'); END""")
            next(flow)
        self.clean()
        self.assertFalse(list(self.g.db.execute("SELECT * FROM transfers")))

    def test_mutations_between_pulls(self):
        for sql in ("UPDATE credentials SET revoked=1", "UPDATE credentials SET expires=1800000000",
                    "UPDATE credentials SET scopes='read files'", "UPDATE boxes SET revision=revision+1",
                    "UPDATE boxes SET state='PAUSED'", "UPDATE jobs SET state='failed'",
                    "UPDATE operations SET action='files'", "UPDATE operations SET frames=NULL",
                    "UPDATE operations SET frames=replace(frames,'committed','different')"):
            with self.subTest(sql=sql):
                with self.stream() as flow:
                    next(flow)
                    with self.s.tx() as db:
                        db.execute(sql)
                    with self.assertRaises(PermissionError):
                        next(flow)
                self.clean()
                with self.s.tx() as db:
                    db.execute("UPDATE credentials SET revoked=0,expires=1800000300,scopes='read files run stop'")
                    db.execute("UPDATE boxes SET revision=?,state='READY'", (self.w.epoch,))
                    db.execute("UPDATE jobs SET state='succeeded'")
                    db.execute("UPDATE operations SET action='commands',frames='[]'")
                    jobs.append(db, self.op, "stdout", self.payload)
                    jobs.append(db, self.op, "exit", "", 0)


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_CELL_ASSETS"),
                     "requires explicitly provisioned KVM fixture")
class CellStream(unittest.TestCase):
    def test_command_preview(self):
        from control.microvm import MicroVM
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with closing(MicroVM(root/"cell", uid(), mode="firecracker-dev",
                                 assets=os.environ["VANDER_CELL_ASSETS"])) as vm, Server(vm) as server:
                thread = Thread(target=server.serve_forever)
                thread.start()
                try:
                    origin = "http://127.0.0.1:" + str(server.server_port)
                    owner = Client(vm.owner, origin)
                    operator = Client(owner.issue("demo", "demo-task")["token"], origin)
                    key = owner.issue("demo", "demo-task", scopes=["read", "run", "files"])
                    with operator.sandbox(task="demo-task", template="summary-v1",
                                          budget_u=1000, ttl_s=45) as box:
                        operator.write(box, "data.json", "[11,23,-4]")
                        op = operator.start(box, ["json-summary", "data.json"])
                        operator.wait(op)
                        output = list(operator.events(op["id"]))[0]["data"].encode()
                        self.assertEqual(json.loads(output)["sum"], 30)
                        g = Gateway(vm, root/"edge")
                        with closing(g.db):
                            def stream():
                                w, viewer = g.enroll(vm.owner, box, key["id"])
                                return Preview(g, w, viewer, op["id"])
                            with stream() as flow:
                                self.assertEqual(b"".join(flow), output)
                            with stream() as flow:
                                self.assertEqual(next(flow), output[:FRAME])
                                owner.revoke(key["id"])
                                with self.assertRaises(PermissionError):
                                    next(flow)
                            self.assertFalse(g.sessions or g.tokens)
                            self.assertEqual(g.db.execute("SELECT used FROM transfers").fetchone()[0],
                                             len(output) + FRAME)
                finally:
                    server.shutdown()
                    thread.join()

    def test_live_guest_terminal(self):
        from control.microvm import MicroVM
        from control.policy import Limits
        from .policy import LIMIT
        from .stream import TerminalGateway, TerminalPreview
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with closing(MicroVM(root/"cell", uid(), mode="firecracker-dev", limits=Limits(seconds=12),
                                 assets=os.environ["VANDER_CELL_ASSETS"])) as vm, Server(vm) as server:
                thread = Thread(target=server.serve_forever)
                thread.start()
                try:
                    origin = "http://127.0.0.1:" + str(server.server_port)
                    owner = Client(vm.owner, origin)
                    key = owner.issue("demo", "demo-task")
                    peer = owner.issue("demo", "demo-task")
                    c = Client(key["token"], origin)
                    with c.sandbox(task="demo-task", template="summary-v1", budget_u=1200, ttl_s=45) as box:
                        def start():
                            op = c.start(box, ["pty-demo", "live"], 10)["id"]
                            with closing(c.events(op)) as events:
                                self.assertEqual(next(events)["data"], "tty ready\n")
                            return op

                        def stream(after=0):
                            w, viewer = g.enroll(vm.owner, box, key["id"])
                            return TerminalPreview(g, w, viewer, after=after)

                        g = TerminalGateway(vm, root/"edge", start())
                        with closing(g.db):
                            with self.assertRaises(PermissionError):
                                g.enroll(vm.owner, box, peer["id"])
                            for bad in (-1,26,False,1.0,"1",None):
                                with self.assertRaises(ValueError):
                                    stream(bad)
                                self.assertFalse(g.sessions or g.tokens)
                                g.select(g.operation)
                            with self.assertRaises(PermissionError), stream(2):
                                self.fail()
                            with stream() as flow:
                                self.assertEqual(next(flow), b"tty ready\n")
                                c.terminal(g.operation, input="sum")
                                self.assertEqual(next(flow), b"21\n")
                                self.assertEqual(c.poll(g.operation)["status"], "pending")
                            c.terminal(g.operation, input="count")
                            c.terminal(g.operation, rows=500, cols=500)
                            with stream(flow.cursor) as resumed:
                                self.assertEqual(next(resumed), b"3\n")
                                self.assertEqual(resumed.cursor, 3)
                                self.assertEqual(g.db.execute("SELECT used FROM transfers").fetchone()[0], 15)
                                c.terminal(g.operation, input="quit")
                                self.assertEqual(list(resumed), [b"size 500x500\n", b"bye\n"])
                                self.assertEqual(resumed.exit_code, 0)
                            self.assertFalse(g.sessions or g.tokens)
                            g.select(start())
                            with stream() as flow:
                                flow.cancel()
                                self.assertEqual(list(flow), [])
                            with stream() as flow:
                                c.cancel(g.operation)
                                with self.assertRaises(PermissionError):
                                    next(flow)
                            self.assertEqual(list(c.events(g.operation))[-1]["channel"], "cancelled")
                            self.assertFalse(g.sessions or g.tokens)
                            g.select(start())
                            with stream() as flow:
                                next(flow)
                                with self.assertRaises(PermissionError):
                                    g.select(uid())
                                with g.db:
                                    g.db.execute("UPDATE transfers SET used=?", (LIMIT,))
                                c.terminal(g.operation, input="count")
                                with self.assertRaises(PermissionError):
                                    next(flow)
                                self.assertEqual(flow.cursor, 1)
                            with g.db:
                                g.db.execute("UPDATE transfers SET used=0")
                            with stream() as flow:
                                self.assertEqual(next(flow), b"tty ready\n")
                                self.assertGreaterEqual(len(g._seen),2)
                                used = g.db.execute("SELECT used FROM transfers").fetchone()[0]
                                self.assertLess(used+FRAME,LIMIT)
                                g.revoke(flow.w)
                                with self.assertRaises(PermissionError):
                                    next(flow)
                                self.assertEqual(flow.cursor,1)
                                self.assertEqual(g.db.execute("SELECT used FROM transfers").fetchone()[0],used)
                            self.assertFalse(g.sessions or g.tokens)
                            c.cancel(g.operation)
                            self.assertEqual(list(c.events(g.operation))[-1]["channel"], "cancelled")
                finally:
                    server.shutdown()
                    thread.join()
