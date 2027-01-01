"""Synthetic admission checks only. No host or guest qualification."""
import unittest

from .placement import Scheduler
from .qualification import Profile, REQUIRED


IMAGE = "a" * 64
CPU = dict(guest_os="linux", arch="x86_64", vcpus=2, memory_mib=4096, gpus=0)


class Admission(unittest.TestCase):
    def setUp(self):
        self.scheduler = Scheduler(":memory:", lambda op, data, proof: proof is True, lambda: 1)
        self.db = self.scheduler.db
        self.addCleanup(self.db.close)
        self.direct = self.scheduler.inventory

    def enroll(self, name, *, proof=True, **changes):
        profile = Profile(name, "kernel", "sku", IMAGE, "synthetic")
        report = dict(boot=name, kernel="kernel", sku="sku", available_cpus=16,
                      memory_mib=122880, os="linux", arch="x86_64", physical_gpus=2,
                      capabilities=CPU, checks=dict.fromkeys(REQUIRED, True),
                      microcode="revision", kvm_api=12)
        self.direct.register(name, report | changes, profile, name == "spare", 1, proof)

    def test_denials_before_queue_or_direct_allocation(self):
        self.enroll("main")
        self.enroll("spare")
        invalid = [None, {}, [], CPU | {"region": "other"}, CPU | {"gpu_enabled": True}]
        for field, values in dict(guest_os=["windows", "macos", "other", "Linux"],
                                  arch=["arm64"], gpus=[-1, 1, False, 0.0, "0"],
                                  vcpus=[1, 2.0], memory_mib=[8192]).items():
            invalid.extend(CPU | {field: v} for v in values)
        for requirements in invalid:
            for call in (self.scheduler.submit, self.direct.place):
                with self.subTest(call=call, requirements=requirements), self.assertRaises(ValueError):
                    call("job", "org", IMAGE, 1, requirements=requirements)
        for table in ("pending", "turns", "allocations"):
            self.assertEqual(self.db.execute(f"SELECT * FROM {table}").fetchall(), [])

    def test_host_checks_and_signature_still_required(self):
        for changes in (dict(os="win32"), dict(arch="arm64"), dict(available_cpus=15),
                        dict(memory_mib=122879), dict(available_cpus=True), dict(proof=False),
                        dict(physical_gpus=False), dict(gpus=1), dict(guest_os="windows"),
                        dict(capabilities=CPU | {"gpus": 1}),
                        dict(capabilities=CPU | {"guest_os": "windows"}),
                        dict(checks=dict.fromkeys(REQUIRED, True) | {"kvm": False})):
            with self.subTest(changes=changes), self.assertRaises((ValueError, PermissionError)):
                self.enroll("main", **changes)
        self.assertFalse(self.db.execute("SELECT * FROM workers").fetchall())

    def test_image_and_spare_binding_and_replay(self):
        self.enroll("main")
        self.scheduler.submit("job", "org", IMAGE, requirements=CPU)
        self.assertIsNone(self.scheduler.reserve())
        self.enroll("spare")
        with self.assertRaises(RuntimeError):
            self.direct.place("other", "org", "b" * 64, 1, requirements=CPU)
        reservation = self.scheduler.reserve()
        self.assertEqual(reservation[0], "main")
        self.assertEqual(self.direct.place("job", "org", IMAGE, 1, requirements=CPU), reservation)
        with self.assertRaises(ValueError):
            self.direct.place("job", "org", IMAGE, 1, requirements=CPU | {"gpus": 1})
        with self.db:
            self.db.execute("UPDATE workers SET cores=15 WHERE spare=1")
        self.scheduler.submit("second", "org", IMAGE, requirements=CPU)
        self.assertIsNone(self.scheduler.reserve())
        with self.assertRaises(RuntimeError):
            self.direct.place("third", "org", IMAGE, 1, requirements=CPU)
