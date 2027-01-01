"""Enable VANDER_XVFB_TEST=1 on a Linux host with private user and network namespaces."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import os
import queue
import secrets
import struct
import sys
import threading
import unittest
from urllib.parse import urlsplit
from unittest.mock import patch
import zlib

from .desktop import panel, serve
from .session import Session


def pixels(png):
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or struct.unpack(">II", png[16:24]) != (580, 230):
        raise AssertionError("Unexpected panel dimensions")
    chunks = bytearray()
    offset = 8
    while offset < len(png):
        size, kind = struct.unpack_from(">I4s", png, offset)
        start = offset + 8
        if kind == b"IDAT":
            chunks.extend(png[start:start+size])
        offset = start + size + 4
    raw = zlib.decompress(chunks)
    if len(raw) != 230*(1 + 3*580):
        raise AssertionError("Expected a full RGB frame")
    return raw


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_XVFB_TEST") == "1",
                     "requires opt-in isolated Linux desktop")
class DesktopTests(unittest.TestCase):
    @contextmanager
    def desktop(self):
        ready, stop = queue.Queue(), threading.Event()
        self.owner = secrets.token_urlsafe(32)
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(serve, self.owner, ready.put, stop)
            try:
                self.origin = ready.get(timeout=15)
                yield
            finally:
                stop.set()
                job.result(timeout=5)

    def post(self, route, expected=200, token=None, **extra):
        conn = HTTPConnection("127.0.0.1", urlsplit(self.origin).port, timeout=3)
        try:
            headers = {"Authorization": "Bearer "+(token or self.owner), "Origin":self.origin, **extra}
            conn.request("POST", "/"+route, headers=headers)
            response = conn.getresponse()
            self.assertEqual(response.status, expected, route)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.read()
        finally:
            conn.close()

    def join(self, route):
        ticket = self.post(route).decode()
        handle = self.post("join", token=ticket).decode()
        self.post("join", 403, ticket)
        return handle

    def test_takeover_record_revoke_restart(self):
        with self.desktop():
            self.post("control", 403, Origin="http://unrelated.invalid")
            view = self.join("invite")
            original = pixels(self.post("frame", token=view))
            self.post("capture", 403, view)
            self.post("input", 403, view, **{"X-Version":"v2"})
            editor = self.join("control")
            self.post("frame", 403, view)
            self.post("input", 400, editor, **{"X-Version":"not accepted"})
            self.post("input", 204, editor, **{"X-Version":"v2.1"})
            updated = pixels(self.post("frame", token=editor))
            self.assertNotEqual(original, updated)
            review = self.join("review")
            self.post("input", 403, editor, **{"X-Version":"v1"})
            self.post("record", 204, review)
            for _ in range(17):
                capture = self.post("capture", token=review)
                self.assertEqual(pixels(capture), updated)
            self.assertEqual(self.post("playback", token=review), capture)
            report = json.loads(self.post("audit"))
            self.assertEqual((report["retained"], report["dropped"]), (16, 1))
            stats = report["desktop"]
            self.assertEqual((stats["frames"], stats["edits"]), (19, 1))
            for name in ("app_cpu_us", "app_peak_kib", "png_bytes"):
                self.assertGreater(stats[name], 0)
            self.post("revoke", 204)
            for route in ("frame", "capture", "playback"):
                self.post(route, 403, review)
            self.assertEqual(json.loads(self.post("audit"))["retained"], 0)
            stale = self.join("control")
        with self.desktop():
            self.post("frame", 403, stale)
            self.assertEqual(pixels(self.post("frame", token=self.join("invite"))), original)

    def test_separate_screens_and_revoke_during_read(self):
        with patch.dict(os.environ, {"DISPLAY":":0", "WAYLAND_DISPLAY":"unrelated"}):
            with panel() as first, panel() as second:
                baseline = pixels(second.screenshot())
                first.fill("v2")
                self.assertNotEqual(pixels(first.screenshot()), baseline)
                self.assertEqual(pixels(second.screenshot()), baseline)
                gate = Session("tenant", "owner")
                token = gate.invite("tenant", "owner", "viewer", scopes=["capture", "record"])
                args = ("tenant", "viewer", gate.exchange("tenant", "viewer", token))
                gate.set_recording(*args, True)

                def interrupted():
                    frame = first.screenshot()
                    gate.revoke("tenant", "owner")
                    return frame

                with self.assertRaises(PermissionError):
                    gate.frame(*args, interrupted, screenshot=True)
                self.assertEqual((gate.frames, gate.dropped), ([], 1))
            self.assertEqual(first.process.returncode, 0)
            self.assertEqual(second.process.returncode, 0)
