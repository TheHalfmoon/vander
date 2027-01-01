"""Independent synthetic worker processes. No real host qualifications."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import json
import multiprocessing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .placement import Scheduler
from .qualification import Profile, REQUIRED


IMAGE = "a"*64


def message(op, data):
    return json.dumps([op, data], sort_keys=True).encode()


def report_for(name, now):
    profile = Profile(name, "kernel", "sku", IMAGE, "synthetic")
    report = dict(boot=name, kernel="kernel", sku="sku", memory_mib=131072, available_cpus=16,
                  checks=dict.fromkeys(REQUIRED, True), microcode="revision", kvm_api=12)
    return [name, report, asdict(profile), name == "c", now]


def worker(channel, name):
    key = Ed25519PrivateKey.generate()
    channel.send((os.getpid(), key.public_key().public_bytes_raw()))
    while (now := channel.recv()) is not None:
        data = report_for(name, now)
        channel.send((data, key.sign(message("register", data))))
    channel.close()


class PlacementTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "fleet.sqlite"
        self.now = 100
        self.keys = {}
        self.stop = Ed25519PrivateKey.generate()
        self.service = self.connect()
        self.addCleanup(self.service.db.close)

    def verify(self, op, data, proof):
        public = self.keys[data[0]] if op == "register" else self.stop.public_key()
        try:
            public.verify(proof, message(op, data))
            return True
        except InvalidSignature:
            return False

    def connect(self):
        return Scheduler(self.path, self.verify, lambda: self.now)

    def enroll(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        context = multiprocessing.get_context("spawn")
        channels = {}
        pids = set()
        for name in "abc":
            parent, child = context.Pipe()
            process = context.Process(target=worker, args=(child, name))
            process.start()
            child.close()
            self.addCleanup(self.shutdown, process, parent)
            self.assertTrue(parent.poll(15))
            pid, key = parent.recv()
            self.keys[name] = Ed25519PublicKey.from_public_bytes(key)
            pids.add(pid)
            channels[name] = (parent, process)
            self.heartbeat(parent)
        self.assertEqual(len(pids), 3)
        return channels

    def shutdown(self, process, pipe):
        if process.is_alive():
            pipe.send(None)
            process.join(5)
        if process.is_alive():
            process.terminate()
            process.join()
        pipe.close()
        process.close()

    def heartbeat(self, channel):
        channel.send(self.now)
        self.assertTrue(channel.poll(10))
        (name, report, profile, spare, now), signature = channel.recv()
        self.service.register(name, report, Profile(**profile), spare, now, signature)

    def test_fairness_and_fencing(self):
        channels = self.enroll()
        s = self.service
        s.submit("blocked", "gpu", "b"*64)
        for name in ["x1", "x2", "x3", "y1", "y2"]:
            s.submit(name, name[0], IMAGE)
        reservations = [s.reserve() for _ in range(4)]
        self.assertEqual([key.identity for _, key in reservations], ["x1", "y1", "x2", "y2"])
        self.assertIsNone(s.reserve())
        host, key = reservations[0]
        channels[host][1].terminate()
        channels[host][1].join(10)
        self.now += 10**10
        for name, (pipe, _) in channels.items():
            if name != host:
                self.heartbeat(pipe)
        self.assertEqual(s.reconcile(), [r for r in reservations if r[0] == host])
        with self.assertRaises(PermissionError):
            s.recover(host, key, "z", b"")
        proof = self.stop.sign(message("fenced-and-empty", [host, key.identity, key.boot, key.epoch]))
        with self.assertRaises(ValueError):
            s.recover(host, key, "x2", proof)
        self.assertIn((host, key), s.reconcile())
        s.recover(host, key, "z", proof)
        with self.assertRaises(KeyError):
            s.recover(host, key, "again", proof)
        self.assertEqual(s.reserve()[1].identity, "x3")
        s.inventory.retire(*reservations[2], self.stop.sign(message("fenced-and-empty", [
            reservations[2][0], "x2", reservations[2][1].boot, 1])))
        new, launch = s.reserve()
        self.assertNotEqual(new, host)
        self.assertEqual((launch.identity, launch.epoch), ("z", 2))
        s.inventory.drain(new)
        self.assertIn((new, launch), s.reconcile())

    def test_concurrent_reserve(self):
        self.enroll()
        for i in range(20):
            self.service.submit(str(i), str(i), IMAGE)

        def schedule(_):
            s = self.connect()
            try:
                return s.reserve()
            finally:
                s.db.close()

        with ThreadPoolExecutor(6) as threads:
            results = list(threads.map(schedule, range(20)))
        self.assertCountEqual([r[0] for r in results if r], list("aaaaabbbbb"))
        self.assertEqual(len({r[1].identity for r in results if r}), 10)
        self.now += 10**10
        self.assertEqual(len(self.service.reconcile()), 10)
        self.assertIsNone(self.service.reserve())
