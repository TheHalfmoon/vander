import json
import unittest
from unittest.mock import Mock
from mcp_stdio import dispatch, invoke
from vander import Client, frames, translate


class Clients(unittest.TestCase):
    def test_cleanup(self):
        c = Client("fixture")
        c.create = Mock(return_value=dict(id="o", resource="b", status="succeeded"))
        c.stop = Mock()
        with self.assertRaises(RuntimeError):
            with c.sandbox(task="task", budget_u=140):
                raise RuntimeError
        c.stop.assert_called_once_with("b")

    def test_frames(self):
        lines = [b"data: " + json.dumps(dict(seq=i, channel=channel)).encode()
                 for i, channel in [(1, "stdout"), (1, "stdout"), (2, "exit")]]
        self.assertEqual(len(list(frames(lines))), 2)
        with self.assertRaises(RuntimeError):
            list(frames(lines[2:]))
        with self.assertRaises(RuntimeError):
            list(frames(lines[:1]))

    def test_compatibility(self):
        for provider, field in (("e2b", "template"), ("daytona", "snapshot")):
            source = {field: "python-v1"}
            result = translate(provider, source, task="t", budget_u=140)
            self.assertEqual(result["template"], "python-v1")
            with self.assertRaises(ValueError):
                translate(provider, dict(source, public=True), task="t", budget_u=140)

    def test_mcp(self):
        c = Mock()
        for tool, args in (("run", {"command": "shell"}), ("read", {"path": "../host"}),
                           ("stop", {"box": "other"}), ("issue", {})):
            with self.assertRaises(ValueError):
                invoke(c, "b", tool, args)
        self.assertFalse(c.mock_calls)
        self.assertEqual(len(dispatch(c, "b", {"method": "tools/list"})["tools"]), 4)
        invoke(c, "b", "usage", {})
        c.usage.assert_called_once_with("b")

    def test_destination(self):
        for url in ("https://example.org", "http://127.0.0.1@localhost", "http://127.0.0.1:80/task"):
            with self.assertRaises(ValueError):
                Client("fixture", url)
        with self.assertRaises(ValueError):
            Client("fixture").inspect("../keys")

    def test_precondition(self):
        c = Client("fixture")
        c.inspect = Mock(return_value={"revision": 3})
        c.request = Mock(return_value={"resource": "b"})
        c.mutate("b", "pause", key="request")
        self.assertEqual(c.request.call_args.kwargs["revision"], 3)
        self.assertEqual(c.request.call_args.kwargs["key"], "request")
