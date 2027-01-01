from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .adapter import Launch
from .contract import validate
from .coordinator import Coordinator
from .firecracker import Machine
from .guardian import exchange
from .qualification import REQUIRED, Profile
from .trial import measure


class Placement(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "fleet"
        self.image = "a"*64
        self.now = 1
        self.fleet = self.connect()
        self.addCleanup(self.fleet.db.close)
        for name in "abc":
            self.enroll(name)

    def connect(self):
        return Coordinator(self.file, lambda op, data, proof: proof == op, lambda: self.now)

    def enroll(self, name, proof="register"):
        p = Profile(name, "kernel", "sku", self.image, "owner")
        r = dict(boot=name, kernel="kernel", sku="sku", memory_mib=131072, available_cpus=16,
                 checks=dict.fromkeys(REQUIRED, True), microcode="revision", kvm_api=12)
        self.fleet.register(name, r, p, name == "c", self.now, proof)

    def test_parallel(self):
        def place(i):
            fleet = self.connect()
            try:
                return fleet.place(str(i), str(i), self.image, 1)[0]
            except RuntimeError:
                return "full"
            finally:
                fleet.db.close()
        with ThreadPoolExecutor(6) as pool:
            names = list(pool.map(place, range(18)))
        self.assertCountEqual(names, ["a"]*5 + ["b"]*5 + ["full"]*8)

    def test_stale(self):
        with self.assertRaises(PermissionError):
            self.enroll("a")
        self.now += 10**10
        with self.assertRaises(PermissionError):
            self.enroll("b", False)
        self.enroll("a")
        with self.assertRaises(RuntimeError):
            self.fleet.place("id", "org", self.image, 2)
        self.enroll("c")
        host, key = self.fleet.place("id", "org", self.image, 2)
        self.assertEqual(host, "a")
        self.assertEqual(self.fleet.drain("a"), [("id",)])
        self.assertEqual(self.fleet.place("id", "org", self.image, 2), (host, key))
        with self.assertRaises(RuntimeError):
            self.fleet.place("id2", "org", self.image, 2)
        with self.assertRaises(PermissionError):
            self.fleet.retire(host, key, True)
        self.fleet.retire(host, key, "fenced-and-empty")
        with self.assertRaises(ValueError):
            self.fleet.place("id", "org", self.image, 2)


class Contract(unittest.TestCase):
    def test_stopped_replay(self):
        from unittest.mock import patch
        from .watch import replay
        from .meter import Window
        with TemporaryDirectory() as folder, patch("runtime.watch.exchange") as send:
            path = Path(folder) / "samples"
            window = Window(path, lambda: True, lambda: 1000)
            try:
                window.arm("box", "boot", 1, 1, 0, 10)
                event = window.tick(lambda: 20)
                key = Launch("box", 1, "boot")
                replay(path, key)
                send.assert_not_called()
                window.fence()
                replay(path, Launch("box", 1, "other"))
                send.assert_not_called()
                replay(path, key)
                send.assert_called_once_with("usage", key, sample=event)
            finally:
                window.close()

    state = "Not started"

    def request(self, method, path, body):
        self.assertEqual(validate(method, path, body), [200 if method == "GET" else 204])
        if method == "GET":
            return dict(state=self.state, id="box", vmm_version="1.19.0")
        if path == "/snapshot/load" or body.get("state") == "Paused":
            self.state = "Paused"
        if body.get("action_type") == "InstanceStart" or body.get("state") == "Resumed":
            self.state = "Running"

    def ready(self):
        self.assertEqual(self.state, "Running")

    def test_contract(self):
        vm = Machine(self, Launch("box", 1, "boot"), lambda k: True)
        vm.create()
        with self.assertRaises(RuntimeError):
            vm.checkpoint()
        vm.pause()
        vm.checkpoint()
        vm.resume()
        vm.stop()
        self.state = "Not started"
        vm.restore()
        self.assertEqual(self.state, "Running")
        with self.assertRaises(PermissionError):
            exchange("authorize", vm.key)

    def test_reject_bad_requests(self):
        for body in ({"guest_cid": True, "uds_path": "/guest.sock"},
                     {"guest_cid": 2, "uds_path": "/guest.sock"},
                     {"guest_cid": 3}, {"guest_cid": 3, "uds_path": "/", "unknown": 0}):
            with self.assertRaises(ValueError):
                validate("PUT", "/vsock", body)

    def test_cgroup(self):
        with TemporaryDirectory() as folder:
            scope = Path(folder)
            for name, value in {"memory.max": str(4352 << 20), "memory.swap.max": "0",
                                "cpu.max": "200000 100000", "pids.max": "256",
                                "cgroup.procs": "12", "cpu.stat": "usage_usec 543"}.items():
                (scope / name).write_text(value)
            self.assertEqual(measure(scope, 12), 543)
            with self.assertRaises(PermissionError):
                measure(scope, 13)
            (scope / "memory.max").write_text("max")
            with self.assertRaises(PermissionError):
                measure(scope, 12)
