"""Dedicated test wallet, HTTP supervisor restart and real Firecracker panels."""
from contextlib import closing
from http.client import HTTPConnection
import json
import multiprocessing
import os
from pathlib import Path
import secrets
import signal
import sys
import tempfile
import unittest
from unittest.mock import patch

from commercial.adapter import Simulator
from .takeover import enroll, takeover, supervise


def provision(path, owner):
    sim = Simulator(path)
    for i, action in enumerate(("consent-v1", "verify", "trial"), 1):
        sim.post("test-1", i, action, i)
    enroll(sim, owner)
    return sim


@unittest.skipUnless(sys.platform == "linux", "Linux owner lock")
class Gate(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.owner = secrets.token_urlsafe(32)
        self.sim = provision(Path(folder)/"test.sim", self.owner)
        self.page = type("Panel", (), {"send": lambda page, command: b"OK"})()

    def test_lock_and_balance(self):
        with self.assertRaises(PermissionError), takeover(self.sim, secrets.token_urlsafe(32), self.page):
            self.fail()
        with takeover(self.sim, self.owner, self.page) as gate:
            with self.assertRaises(BlockingIOError), takeover(self.sim, self.owner, self.page):
                self.fail()
            with self.assertRaises(PermissionError):
                gate.invite("lab","owner","viewer",scopes=["record"])
            token = gate.invite("lab","owner","viewer",scopes=["input"])
            handle = gate.exchange("lab","viewer",token)
            self.sim.post("test-1", 4, "withdraw", 4)
            with self.assertRaises(PermissionError):
                gate.input("lab","viewer",handle,self.fail)
            with self.assertRaises(PermissionError):
                gate.frame("lab","viewer",handle,self.fail)
            self.assertEqual(gate.report("lab","owner")["desktop_u"], 0)

    def test_failed_panel(self):
        from threading import Event, Thread
        from queue import Queue
        from .desktop import DesktopFailure
        def fail(*args):
            raise DesktopFailure("interrupted")
        self.page.get_by_label = lambda label: self.page
        self.page.fill = fail
        ready,stop = Queue(),Event()
        thread = Thread(target=supervise,args=(self.sim,self.owner,self.page,ready.put,stop))
        thread.start()
        try:
            url = ready.get(timeout=4)
            def post(path,token,expected=200):
                with closing(HTTPConnection(url[7:],timeout=3)) as conn:
                    conn.request("POST","/"+path,b"",{"Origin":url,"Authorization":"Bearer "+token,
                                                       "X-Version":"v22"})
                    response = conn.getresponse()
                    self.assertEqual(response.status,expected)
                    return response.read().decode()
            handle = post("join",post("control",self.owner))
            post("input",handle,503)
        finally:
            stop.set()
            thread.join(4)
        self.assertFalse(thread.is_alive())
        with takeover(self.sim,self.owner,self.page) as gate:
            report = gate.report("lab","owner")
            self.assertEqual(report["desktop_u"],0)
            self.assertEqual(self.page.version,"v1")
            self.assertIn("edit-uncertain",[row[4] for row in report["history"]])

    def test_uncertain_edit(self):
        with takeover(self.sim, self.owner, self.page) as gate:
            token = gate.invite("lab","owner","viewer",scopes=["input"])
            handle = gate.exchange("lab","viewer",token)
            original = gate.write

            def interrupt(db, action, **kwargs):
                if action == "edit":
                    raise InterruptedError
                original(db,action,**kwargs)
            with patch.object(gate, "write", side_effect=interrupt), self.assertRaises(InterruptedError):
                gate.input("lab","viewer",handle,lambda: setattr(self.page,"version","v3"))
            self.assertTrue(gate.closed)
        with takeover(self.sim, self.owner, self.page) as gate:
            self.assertEqual(self.page.version, "v1")
            self.assertEqual(gate.report("lab","owner")["desktop_u"], 0)
            with self.assertRaises(PermissionError):
                gate.input("lab","viewer",handle,self.fail)

    def test_failed_frame_audit(self):
        from .test_recording import PNG
        with takeover(self.sim,self.owner,self.page) as gate:
            grant = gate.invite("lab","owner","viewer")
            handle = gate.exchange("lab","viewer",grant)
            with patch.object(gate,"write",side_effect=OSError), self.assertRaises(OSError):
                gate.frame("lab","viewer",handle,lambda:PNG)
            self.assertTrue(gate.closed)
            with self.assertRaises(PermissionError):
                gate.frame("lab","viewer",handle,self.fail)
        with takeover(self.sim,self.owner,self.page) as gate:
            report = gate.report("lab","owner")
            self.assertEqual(report["desktop_u"],0)
            self.assertNotIn("edit-uncertain",[row[4] for row in report["history"]])

    def test_audit_failure_closes_access(self):
        with takeover(self.sim, self.owner, self.page) as gate:
            token = gate.invite("lab","owner","viewer",scopes=["input"])
            handle = gate.exchange("lab","viewer",token)
            with patch.object(gate,"write",side_effect=OSError), self.assertRaises(OSError):
                gate.revoke("lab","owner")
            self.assertTrue(gate.closed)
            with self.assertRaises(PermissionError):
                gate.input("lab","viewer",handle,self.fail)


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_TAKEOVER") == "1",
                     "fresh dedicated delegated scope required")
class Live(unittest.TestCase):
    def test_kill(self):
        from lab import smoke
        from lab.scope import delegated
        from .guest import panel, build
        smoke.bounded_unit()
        ctx = multiprocessing.get_context("fork")
        owner = secrets.token_urlsafe(32)
        metrics = dict(frames=0, edits=0, png_bytes=0)

        def post(path, key, expected=200):
            with closing(HTTPConnection(url[7:], timeout=4)) as conn:
                conn.request("POST", "/"+path, b"", {"Origin": url, "Authorization": "Bearer "+key,
                                                      "X-Version": "v22"})
                response = conn.getresponse()
                self.assertEqual(response.status, expected, path)
                return response.read()

        with delegated() as scope, tempfile.TemporaryDirectory(dir="/tmp") as folder:
            root = Path(folder)
            build(Path(os.environ["VANDER_CELL_ASSETS"]), root)
            sim = provision(root/"test.sim", owner)
            for generation in (1,2):
                work = root/str(generation)
                work.mkdir()
                for name in ("firecracker","kernel","initrd"):
                    os.link(root/name, work/name)
                with panel(scope, work, metrics) as page:
                    stop = ctx.Event()
                    parent, child = ctx.Pipe(duplex=False)
                    proc = ctx.Process(target=supervise, args=(sim,owner,page,child.send,stop))
                    proc.start()
                    child.close()
                    try:
                        with parent:
                            self.assertTrue(parent.poll(5))
                            url = parent.recv()
                        if generation == 1:
                            post("control", secrets.token_urlsafe(32), 403)
                            grant = post("control",owner).decode()
                            handle = post("join",grant).decode()
                            post("join",grant,403)
                            before = post("frame",handle)
                            post("input",handle,204)
                            changed = post("frame",handle)
                            self.assertNotEqual(changed,before)
                            proc.kill()
                        else:
                            post("input",handle,403)
                            post("frame",handle,403)
                            post("join",grant,403)
                            report = json.loads(post("audit",owner))
                            self.assertFalse(report["joined"])
                            self.assertEqual((report["generation"],report["desktop_u"]), (2,5))
                            self.assertEqual(report["history"][-1][4], "recover-revoked")
                            fresh = post("join",post("invite",owner).decode()).decode()
                            post("input",fresh,403)
                            self.assertEqual(post("frame",fresh),changed)
                            post("revoke",owner,204)
                            post("frame",fresh,403)
                            report = json.loads(post("audit",owner))
                            self.assertEqual((report["available_u"],report["desktop_u"]), (1999994,6))
                            self.assertEqual(report["history"][-1][4], "revoke")
                    finally:
                        if generation == 2:
                            stop.set()
                        proc.join(4)
                        if proc.is_alive():
                            proc.kill()
                            proc.join(3)
                    self.assertEqual(proc.exitcode, -signal.SIGKILL if generation == 1 else 0)
                self.assertIsNotNone(page.process.vmm.poll())
            self.assertGreater(smoke.clean(scope)["cpu_stat"]["usage_usec"], 0)
            self.assertEqual(sim.history("test-1")[-1]["wallet"]["usage"],6)
            for secret in (owner,grant,handle,fresh):
                self.assertNotIn(secret.encode(),sim.path.read_bytes())
