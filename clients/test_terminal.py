import io
import json
import os
import unittest
from unittest.mock import Mock, patch

from mcp_stdio import invoke
from vander import Client, main


class Terminal(unittest.TestCase):
    def test_replay(self):
        response = Mock(status=200)
        response.read.return_value = b'{"id":"op","seq":1}'
        with patch("vander.http.client.HTTPConnection") as factory:
            conn = factory.return_value
            conn.getresponse.side_effect = [ConnectionResetError(), response]
            ack = Client("fixture").terminal("op", input="sum")
            self.assertEqual(ack, dict(id="op", seq=1))
            first, second = conn.request.call_args_list
            self.assertEqual(first, second)
            method, path, payload, headers = first.args
            self.assertEqual((method, path), ("POST", "/v1/operations/op/terminal"))
            self.assertEqual(json.loads(payload), dict(input="sum"))
            self.assertTrue(headers["Idempotency-Key"])
            self.assertNotIn("If-Match", headers)

    def test_controls(self):
        c = Client("fixture")
        c.request = Mock()
        for bad in ({}, dict(input="sum\nquit"), dict(rows=True, cols=24), dict(rows=1),
                    dict(cols=1, rows=501), dict(input=None, rows=1, cols=2),
                    dict(input="sum", key=""), dict(input="count", key="x y")):
            with self.assertRaises(ValueError):
                c.terminal("op", **bad)
        c.request.assert_not_called()
        for bad in (dict(id="wrong", seq=1), dict(id="op", seq=True), dict(id="op", seq=0)):
            c.request.return_value = bad
            with self.assertRaises(RuntimeError):
                c.terminal("op", input="quit")

    def test_mcp(self):
        c = Mock()
        resize = dict(operation="op", rows=1, cols=500, key="resize")
        with patch.dict(os.environ, VANDER_ENABLE_TERMINAL="0"):
            with self.assertRaises(ValueError):
                invoke(c, "b", "terminal", resize)
            with self.assertRaises(ValueError):
                invoke(c, "b", "start", dict(command="pty-demo"))
        with patch.dict(os.environ, VANDER_ENABLE_TERMINAL="1"):
            for bad in (dict(resize, input="sum"), dict(resize, rows=None), dict(resize, box="other")):
                with self.assertRaises(ValueError):
                    invoke(c, "b", "terminal", bad)
            self.assertFalse(c.mock_calls)
            invoke(c, "b", "start", dict(command="pty-demo"))
            c.start.assert_called_once_with("b", ["pty-demo", "live"], timeout_s=30)
            c.poll.return_value = dict(id="op", resource="other")
            with self.assertRaises(ValueError):
                invoke(c, "b", "terminal", resize)
            c.terminal.assert_not_called()
            c.poll.return_value["resource"] = "b"
            invoke(c, "b", "terminal", resize)
            c.terminal.assert_called_once_with("op", rows=1, cols=500, key="resize")
            c.events.return_value = [dict(seq=2), dict(seq=3)]
            frames = invoke(c, "b", "events", dict(operation="op", after=1, limit=1))
            self.assertEqual(frames, [dict(seq=2)])

    def test_cli(self):
        with patch("vander.Client") as factory, patch("sys.stdout", new_callable=io.StringIO) as output:
            c = factory.return_value
            c.terminal.return_value = dict(id="op", seq=2)
            with patch("sys.argv", ["vander", "terminal", "op", "--input", "count", "--key", "k"]):
                self.assertEqual(main(), 0)
                c.terminal.assert_called_once_with(operation="op", input="count", key="k")
                self.assertEqual(json.loads(output.getvalue()), c.terminal.return_value)
            with patch("sys.argv", ["vander", "terminal", "op", "--rows", "24", "--cols", "80"]):
                self.assertEqual(main(), 0)
                c.terminal.assert_called_with(operation="op", rows=24, cols=80, key=None)
            c.events.return_value = [dict(channel="stdout"), dict(channel="timeout")]
            with patch("sys.argv", ["vander", "events", "op", "--limit", "1"]):
                self.assertEqual(main(), 0)
