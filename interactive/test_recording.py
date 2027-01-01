"""Offline, synthetic recordings only. No external service or desktop required."""
from contextlib import closing
from http.client import HTTPConnection
from http.server import HTTPServer
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .desktop import DesktopHandler
from .live import Handler
from .recording import Recording
from .session import Session

PNG = b"\x89PNG\r\n\x1a\nsynthetic-private-frame"


class EncryptedTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "private.sqlite"
        self.key = secrets.token_bytes(32)
        self.now = 100

    def open(self, source="browser", **options):
        store = Recording(self.path, self.key, "lab", "owner", source,
                          clock=lambda: self.now, **options)
        self.addCleanup(store.close)
        self.store = store
        self.gate = Session("lab", "owner", archive=store, clock=lambda: self.now)
        return self.gate

    def start(self, scopes=("record", "persist")):
        ticket = self.gate.invite("lab", "owner", "viewer", scopes=scopes)
        args = ("lab", "viewer", self.gate.exchange("lab", "viewer", ticket))
        self.gate.set_recording(*args, True)
        return args

    def http_fixture(self, source, handler):
        gate = self.open(source)
        owner = secrets.token_urlsafe(32)
        with HTTPServer(("127.0.0.1", 0), handler) as server:
            server.address = "127.0.0.1:" + str(server.server_port)
            server.gate, server.owner = gate, owner
            server.page = SimpleNamespace(screenshot=lambda: PNG)
            worker = threading.Thread(target=server.serve_forever, args=(.02,))
            worker.start()

            def request(route, token, expected=200):
                with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as client:
                    client.request("POST", "/" + route, headers={
                        "Authorization": "Bearer " + token, "Origin": "http://" + server.address})
                    response = client.getresponse()
                    self.assertEqual(response.status, expected, route)
                    return response.read().decode("latin1")
            try:
                request("persist", secrets.token_urlsafe(32), 403)
                handle = request("join", request("persist", owner))
                request("record", handle, 204)
                self.assertEqual(request("frame", handle).encode("latin1"), PNG)
                request("pause", handle, 204)
                self.assertEqual(request("playback", handle).encode("latin1"), PNG)
                self.assertNotIn(PNG, self.path.read_bytes())
                request("revoke", owner, 204)
                request("playback", handle, 403)
                self.assertEqual(self.store.db.execute("SELECT count(*) FROM frames").fetchone(), (0,))
                events = self.store.history("lab", "owner")
                self.assertEqual([e[2] for e in events],
                                 ["consent", "recording", "paused", "playback", "revoke"])
            finally:
                server.shutdown()
                worker.join()

    def test_browser(self):
        self.http_fixture("browser", Handler)

    def test_guest(self):
        self.http_fixture("guest", DesktopHandler)

    def test_explicit_consent(self):
        gate = self.open()
        with self.assertRaises(PermissionError):
            self.start(["persist"])
        args = self.start(["record"])
        gate.frame(*args, lambda: PNG)
        self.assertFalse(self.store.sweep())
        self.assertEqual(self.store.history("lab", "owner"), [])

    def test_crash_recovery(self):
        script = """
import os, sys
from interactive.recording import Recording
from interactive.session import Session
from interactive.test_recording import PNG
store = Recording(sys.argv[1], sys.stdin.buffer.read(), "lab", "owner", "guest", clock=lambda:100)
gate = Session("lab", "owner", archive=store)
ticket = gate.invite("lab", "owner", "viewer", scopes=["record", "persist"])
args = "lab", "viewer", gate.exchange("lab", "viewer", ticket)
gate.set_recording(*args, True)
gate.frame(*args, lambda: PNG)
print(args[-1], flush=True)
store.db.execute("DELETE FROM frames")
os._exit(47)
"""
        result = subprocess.run([sys.executable, "-B", "-c", script, str(self.path)],
                                input=self.key, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 47, result.stderr)
        gate = self.open("guest")
        with self.assertRaises(PermissionError):
            gate.playback("lab", "viewer", result.stdout.decode().strip())
        for identity in [("lab", "viewer"), ("other", "owner")]:
            for operation in [self.store.recover, self.store.history, self.store.delete]:
                with self.assertRaises(PermissionError):
                    operation(*identity)
        self.assertEqual(self.store.recover("lab", "owner"), (PNG,))
        self.store.delete("lab", "owner")
        with self.assertRaises(PermissionError):
            self.store.recover("lab", "owner")
        self.assertEqual([e[2] for e in self.store.history("lab", "owner")][-3:],
                         ["interrupted", "recover", "delete"])

    def test_expiry_during_playback(self):
        gate = self.open(retention=5)
        args = self.start()
        gate.frame(*args, lambda: PNG)
        original = self.store._aad

        def advance(*values):
            self.now += 5
            return original(*values)
        with patch.object(self.store, "_aad", side_effect=advance):
            with self.assertRaises(PermissionError):
                gate.playback(*args)
        self.assertFalse(self.store.sweep())
        self.assertFalse(gate.report("lab", "owner")["joined"])

    def test_revoke_during_capture(self):
        gate = self.open()
        args = self.start()
        with self.assertRaises(PermissionError):
            gate.frame(*args, lambda: gate.revoke("lab", "owner") or PNG)
        self.assertFalse(self.store.sweep())
        self.assertEqual(gate.dropped, 1)

    def test_ring_and_corruption(self):
        gate = self.open()
        args = self.start()
        frames = [PNG+bytes([i]) for i in range(19)]
        for frame in frames:
            gate.frame(*args, lambda: frame)
        self.assertEqual(gate.playback(*args), tuple(frames[-16:]))
        self.assertEqual(gate.dropped, 3)
        with self.store.db as db:
            db.execute("UPDATE frames SET data=(SELECT data FROM frames WHERE seq=18) WHERE seq=19")
        with self.assertRaisesRegex(PermissionError, "invalid recording"):
            gate.playback(*args)
