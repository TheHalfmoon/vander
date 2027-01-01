from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import socket
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from runtime.adapter import Launch
from runtime.firecracker import Journal, Machine, Peer, UnixAPI
from runtime.guest import answer, check, line
import time


class Script:
    state = "Not started"
    starts = 0

    def request(self, method, path, body):
        if method == "GET":
            return dict(id="box", state=self.state, vmm_version="1.19.0")
        if path == "/actions" and body["action_type"] == "InstanceStart":
            self.state = "Running"
            self.starts += 1
            raise TimeoutError()
        if method == "PATCH":
            self.state = "Paused" if body["state"] == "Paused" else "Running"
        return {}

    def ready(self):
        pass


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "claim.sqlite"
        self.j = Journal(self.file)
        self.addCleanup(lambda: self.j.db.close())
        self.key = Launch("box", 1, "boot-a")
        self.api = Script()
        self.vm = Machine(self.api, self.key, lambda key: key == self.key)

    def lost(self):
        with self.assertRaises(TimeoutError):
            self.j.claim(self.vm)

    def test_restart(self):
        self.lost()
        self.j.db.close()
        self.j = Journal(self.file)
        with self.assertRaises(sqlite3.IntegrityError):
            self.j.claim(self.vm)
        self.assertEqual(self.api.starts, 1)
        self.assertEqual(self.j.recover(self.vm, [self.key]), "READY")
        self.vm.pause()
        self.vm.resume()
        self.j.stop(self.vm)
        self.assertEqual(self.j.state(self.key), "STOPPING")
        self.assertEqual(self.j.recover(self.vm, [self.key]), "QUARANTINE")
        self.assertEqual(self.j.recover(self.vm, [], True), "RETIRED")

    def test_ambiguous(self):
        self.lost()
        self.assertEqual(self.j.recover(self.vm, [self.key]*2), "QUARANTINE")
        self.assertEqual(self.j.recover(self.vm, [self.key]), "QUARANTINE")

    def test_expired(self):
        self.vm.grant = lambda k: 1
        with self.assertRaises(PermissionError):
            self.j.claim(self.vm)
        self.assertEqual(self.api.starts, 0)
        self.assertEqual(self.j.recover(self.vm, []), "QUARANTINE")

    def test_hold(self):
        with self.assertRaises(PermissionError):
            UnixAPI(Peer(Path("/"), 1, 2)).request("PUT", "/actions", {})

    def test_guest(self):
        left, right = socket.socketpair()
        def guest():
            self.assertEqual(line(right, time.monotonic()+1), b"CONNECT 5210")
            right.sendall(b"OK 1073741824\n")
            answer(right)
        with left, right, ThreadPoolExecutor(1) as pool:
            task = pool.submit(guest)
            check(left)
            task.result()

    def test_reject_commands(self):
        left, right = socket.socketpair()
        with left, right:
            left.sendall(b"EXEC something\n")
            with self.assertRaises(ValueError):
                answer(right)

    @unittest.skipUnless(hasattr(socket, "SO_PEERCRED") and os.geteuid(), "unprivileged Linux only")
    def test_real_unix(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as folder, socket.socket(socket.AF_UNIX) as server:
            server.bind(folder + "/api.socket")
            server.listen()
            server.settimeout(2)
            api = UnixAPI(Peer(Path(folder), os.getuid(), os.getpid()))

            def respond():
                for expected in (b"GET / HTTP/1.1", b"PUT /actions HTTP/1.1"):
                    with server.accept()[0] as client:
                        client.settimeout(2)
                        stream = client.makefile("rb")
                        with stream:
                            self.assertEqual(stream.readline().strip(), expected)
                            size = 0
                            while (header := stream.readline()) not in (b"\r\n", b""):
                                if header.lower().startswith(b"content-length:"):
                                    size = int(header.split(b":")[1])
                            if size:
                                self.assertEqual(stream.read(size), b'{"action_type": "InstanceStart"}')
                                client.sendall(b"HTTP/1.1 204 No Content\r\n\r\n")
                            else:
                                client.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}')

            with ThreadPoolExecutor(1) as pool:
                task = pool.submit(respond)
                self.assertEqual(api.request("GET", "/", None), {})
                with patch("runtime.firecracker.launch"):
                    api.request("PUT", "/actions", {"action_type": "InstanceStart"})
                task.result()


class Admission(unittest.TestCase):
    def test_all_checks_mandatory(self):
        from runtime.qualification import Profile, REQUIRED, blockers
        profile = Profile("boot", "kernel", "cpu", "a"*64, "approval")
        report = dict(boot="boot", kernel="kernel", sku="cpu", kvm_api=12,
                      microcode="revision", checks=dict.fromkeys(REQUIRED, True))
        self.assertEqual(blockers(report), ["approved_profile"])
        self.assertEqual(blockers(report, profile, lambda p: 1), ["approved_profile"])
        self.assertEqual(blockers(report, profile, lambda p: True), [])
        for name in REQUIRED:
            report["checks"][name] = 1
            self.assertIn(name, blockers(report, profile, lambda p: True))
            report["checks"][name] = True
        report["boot"] = "next-boot"
        self.assertIn("approved_profile", blockers(report, profile, lambda p: True))
