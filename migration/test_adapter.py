import json
import unittest
from pathlib import Path
from unittest.mock import Mock

from clients.vander import APIError, Client, frames
from migration.adapter import PROFILES, UnsupportedFeature, plan, replay

FIXTURES = json.loads(Path(__file__).with_name("golden.json").read_text())
SCOPE = dict(task="demo-task", budget_u=50000)


class Lab(Client):
    """Use real SDK request construction and event parsing, with no sockets."""
    def __init__(self, terminal="exit", code=0):
        super().__init__("synthetic-only", "http://127.0.0.1", deadline_ms=30000)
        self.calls = []
        self.terminal = terminal
        self.code = code

    def request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if method == "GET":
            if "/files?" in path:
                return {"text":"ok"}
            return dict(id="box", revision=2, state="READY")
        if self.terminal == "denied" and path.endswith("/commands"):
            raise APIError(403, {"code":"DENIED"}, "k")
        return dict(id="op", resource="box", status="succeeded", error=None)

    def events(self, operation, after=0):
        stdout = dict(seq=1, channel="stdout", data="ok", exit_code=None)
        terminal = dict(seq=2, channel=self.terminal, data="", exit_code=self.code)
        lines = [line for event in (stdout, terminal)
                 for line in (b"data: " + json.dumps(event).encode() + b"\n", b"\n")]
        return frames(lines, after)


class Golden(unittest.TestCase):
    def test_request_parity(self):
        self.assertEqual(set(PROFILES), set(FIXTURES))
        for profile, recipe in FIXTURES.items():
            lab = Lab()
            out = replay(lab, profile, recipe, **SCOPE, key="first")
            self.assertEqual(out[0][0]["data"], "ok")
            self.assertEqual(out[0][-1]["exit_code"], 0)
            self.assertEqual(lab.calls, [
                ("POST","/sandboxes",dict(key="first", body=dict(**SCOPE,template="python-v1",ttl_s=600))),
                ("GET","/sandboxes/box",{}),
                ("POST","/sandboxes/box/commands",dict(key=None,revision=2,body=dict(argv=["echo","ok"],timeout_s=5))),
                ("DELETE","/sandboxes/box",{"key":None})])

    def test_files_and_lifecycle(self):
        for profile, (start, run, end) in FIXTURES.items():
            steps = [start, dict(op="write",path="hello.py",text="ok")]
            if profile.startswith("e2b"):
                steps += [dict(op=name) for name in ("pause","connect","resume")]
            steps += [dict(op="read",path="hello.py"), end]
            lab = Lab()
            self.assertEqual(replay(lab, profile, steps, **SCOPE, key="one")[-1],"ok")
            self.assertEqual(lab.calls[2][0:2],("PUT","/sandboxes/box/files"))
            if profile.startswith("e2b"):
                self.assertEqual([path for verb,path,_ in lab.calls if verb=="POST"],
                                 ["/sandboxes","/sandboxes/box/pause","/sandboxes/box/resume"])

    def test_failure_cleanup(self):
        for profile,(start,run,end) in FIXTURES.items():
            for terminal, code in (("exit",7),("timeout",None),("cancelled",None),("denied",None)):
                lab = Lab(terminal,code)
                def invoke():
                    return replay(lab,profile,[start,run,run,end],**SCOPE,key="one")
                if terminal == "denied":
                    with self.assertRaises(APIError) as ctx:
                        invoke()
                    self.assertEqual(ctx.exception.status,403)
                else:
                    out = invoke()
                    self.assertEqual(len(out),1)
                    self.assertEqual((out[0][-1]["channel"],out[0][-1]["exit_code"]),(terminal,code))
                self.assertEqual(lab.calls[-1][0],"DELETE")

    def test_reject_before_create(self):
        for profile,(start,run,end) in FIXTURES.items():
            lab = Lab()
            for bad in [dict(op=x) for x in ("stop","archive","preview","resume","create")] + [
                    dict(run,background=True),dict(run,argv="pwd"),dict(run,argv=["sh","-c","pwd"]),
                    dict(op="read",path="../x"),dict(op="preview",public=True)]:
                with self.assertRaises(UnsupportedFeature):
                    replay(lab,profile,[start,run,bad,end],**SCOPE,key="one")
            for field in ("token","image","network","public","envs"):
                with self.assertRaises(UnsupportedFeature):
                    replay(lab,profile,[dict(start,**{field:True}),run,end],**SCOPE,key="one")
            self.assertFalse(lab.calls)

    def test_boundaries(self):
        profile = "e2b-js@2.68.0"
        start, run, end = FIXTURES[profile]
        for value in (True,0,1,1001,301000):
            with self.assertRaises(UnsupportedFeature):
                plan(profile,[start,dict(run,timeoutMs=value),end],**SCOPE)
        for budget in (True,139,1000001):
            with self.assertRaises(UnsupportedFeature):
                plan(profile,[start,end],task="task",budget_u=budget)
        with self.assertRaises(UnsupportedFeature):
            plan("daytona@latest",[start,end],**SCOPE)
