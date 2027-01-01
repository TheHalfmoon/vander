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
        lines = [b"data: " + json.dumps(dict(seq=i, channel=channel, data="", exit_code=0 if i == 2 else None)).encode()
                 for i, channel in [(1, "stdout"), (1, "stdout"), (2, "exit")]]
        lines = [line for item in lines for line in (item + b"\n", b"\n")]
        self.assertEqual(len(list(frames(lines))), 2)
        with self.assertRaisesRegex(RuntimeError, "Missing terminal event"):
            list(frames(lines[:-1]))
        with self.assertRaises(RuntimeError):
            list(frames(lines[4:]))
        with self.assertRaises(RuntimeError):
            list(frames(lines[:1]))

    def test_bad_frame(self):
        for item in (dict(seq=1, channel='exit', exit_code=None, data=''),
                     dict(seq=1, channel='bogus', exit_code=0, data=''),
                     dict(seq=True, channel='exit', exit_code=0, data='')):
            with self.assertRaisesRegex(RuntimeError, 'Invalid stream frame'):
                list(frames([b'data: ' + json.dumps(item).encode() + b'\n', b'\n']))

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
        listed = dispatch(c, "b", {"method": "tools/list"})["tools"]
        self.assertEqual({tool["name"] for tool in listed}, {
            "usage", "read", "run", "stop", "system", "tree", "samples", "start", "poll", "events", "cancel"})
        invoke(c, "b", "usage", {})
        c.usage.assert_called_once_with("b")

    def test_mcp_operations(self):
        c = Mock()
        c.poll.return_value = {"id": "op", "resource": "different"}
        with self.assertRaises(ValueError):
            invoke(c, "b", "cancel", {"operation": "op"})
        c.cancel.assert_not_called()
        c.poll.return_value["resource"] = "b"
        c.events.return_value = [{"seq": 2, "channel": "cancelled"}]
        progress = Mock()
        invoke(c, "b", "events", {"operation": "op", "after": 1}, progress)
        progress.assert_called_once_with(c.events.return_value[0])
        invoke(c, "b", "cancel", {"operation": "op"})
        c.cancel.assert_called_once_with("op")
        for name in ("tree", "samples"):
            invoke(c, "b", name, {})
            getattr(c, name).assert_called_once_with("b")

    def test_mcp_replay_and_interruption(self):
        c = Mock()
        start = dict(command="pwd", key="stable", revision=3)
        invoke(c, "b", "start", start)
        c.start.assert_called_once_with("b", ["pwd"], timeout_s=5, key="stable", revision=3)
        for bad in (dict(command="pwd", key="abc"), dict(start, key=""), dict(start, revision=True)):
            with self.assertRaises(ValueError):
                invoke(c, "b", "start", bad)
        c.poll.return_value = dict(id="op", resource="b")
        invoke(c, "b", "cancel", dict(operation="op", key="cancel"))
        c.cancel.assert_called_once_with("op", key="cancel")
        invoke(c, "b", "stop", dict(key="stop"))
        c.stop.assert_called_once_with("b", key="stop")
        frame = dict(seq=1, channel="stdout", data="before disconnect", exit_code=None)

        def broken():
            yield frame
            raise TimeoutError("Stream deadline, operation=op after=1")

        for name, args in (("events", dict(operation="op", after=0)), ("run", dict(command="pwd"))):
            getattr(c, name).return_value = broken()
            reply = dispatch(c, "b", dict(method="tools/call", params=dict(name=name, arguments=args)))
            self.assertTrue(reply["isError"])
            self.assertEqual(json.loads(reply["content"][0]["text"])["partial"], [frame])

    def test_operation_failure(self):
        c = Client("fixture")
        with self.assertRaisesRegex(RuntimeError, "LEASE_EXPIRED"):
            c.wait(dict(id="op", resource="b", status="failed", error="LEASE_EXPIRED"))
        with self.assertRaises(ValueError):
            list(c.events("op", -1))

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

class QueueIntegration(unittest.TestCase):
    def test_cancel_before_worker_claim(self):
        """Exercise loopback HTTP with a real queue but no Linux worker."""
        import os
        import subprocess
        import sys
        import tempfile
        import threading
        from pathlib import Path
        from control.__main__ import Server
        from control.service import Service
        from control.store import uid

        owner = uid()
        with tempfile.TemporaryDirectory() as tmp:
            service = Service(Path(tmp) / "queue.db", owner, mode="linux-dev", clock=lambda: 1800000000)
            with Server(service) as server:
                url = f"http://127.0.0.1:{server.server_port}"
                thread = threading.Thread(target=super(Server, server).serve_forever)
                thread.start()
                try:
                    admin = Client(owner, url)
                    scoped = admin.issue("demo", "demo-task")
                    client = Client(scoped["token"], url)
                    env = dict(os.environ, VANDER_KEY=scoped["token"], VANDER_URL=url)
                    cli = [sys.executable, "-B", str(Path(__file__).with_name("vander.py"))]
                    with client.sandbox(task="demo-task", budget_u=50000) as box:
                        op = invoke(client, box, "start", {"command": "pwd"})
                        self.assertEqual(op["status"], "pending")
                        result = subprocess.run(cli + ["cancel", op["id"]], env=env,
                                                capture_output=True, timeout=10)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(json.loads(result.stdout)["resource"], box)
                        stream = subprocess.run(cli + ["events", op["id"]], env=env,
                                                capture_output=True, timeout=10)
                        self.assertEqual(stream.returncode, 130, stream.stderr)
                        self.assertEqual(json.loads(stream.stdout)["channel"], "cancelled")
                        self.assertEqual(client.poll(op["id"])["error"], "CANCELLED")
                        self.assertEqual(client.samples(box)["items"], [])
                finally:
                    server.shutdown()
                    thread.join()

class Retry(unittest.TestCase):
    def test_early_timer(self):
        from unittest.mock import patch
        from vander import _interrupt_at
        with patch('vander.time.monotonic',side_effect=[1.75,1.875,2.0]), \
                patch('vander.time.sleep') as sleep, patch('vander.socket.socket') as socket:
            _interrupt_at(socket,2.0)
            self.assertEqual([c.args for c in sleep.call_args_list],[(.25,),(.125,)])
            socket.shutdown.assert_called_once()

    def test_deadline(self):
        from unittest.mock import patch
        response = Mock(status=503)
        response.getheader.return_value = '1'
        with patch('vander.time.monotonic',side_effect=[0,0,0,29.5]), patch('vander.http.client.HTTPConnection') as factory:
            factory.return_value.getresponse.return_value = response
            with self.assertRaisesRegex(TimeoutError,'deadline'):
                Client('test').system()
            self.assertEqual(factory.call_count,1)

    def test_invalid_delay(self):
        from unittest.mock import patch
        from vander import APIError
        response = Mock(status=429)
        response.getheader.return_value = '0.1'
        response.read.return_value = b'{"code":"RATE_LIMIT"}'
        with patch('vander.http.client.HTTPConnection') as factory:
            factory.return_value.getresponse.return_value = response
            with self.assertRaisesRegex(APIError, '429 RATE_LIMIT'):
                Client('test').system()
            self.assertEqual(factory.call_count, 1)

    def test_retry(self):
        from unittest.mock import patch
        response = Mock(status=200)
        response.read.return_value = b'{"resource":"id"}'
        with patch('vander.http.client.HTTPConnection') as factory:
            conn=factory.return_value
            conn.getresponse.side_effect=[ConnectionResetError(),response]
            result=Client('test').request('POST','/sandboxes',body={'a':1},key='stable',revision=8)
            self.assertEqual(result['resource'],'id')
            self.assertEqual(conn.request.call_count,2)
            self.assertEqual(conn.request.call_args_list[0],conn.request.call_args_list[1])
