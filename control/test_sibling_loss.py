"""Two concurrent Firecracker restores, one cancellation and independent settlement."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

from clients.vander import APIError, Client
from . import test_microvm
from .store import uid


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_CELL_ASSETS"),
                     "requires provisioned KVM assets and two guest slots")
class Cancellation(unittest.TestCase):
    setUp = test_microvm.Journey.setUp
    provision = test_microvm.Journey.provision

    def test_preboot_quarantine(self):
        from .microvm import Channel
        self.provision("cold")
        key = self.owner.issue("cold", "cold", scopes=["run","read","files","stop","fork"])
        c = Client(key["token"], self.endpoint)
        opts = dict(task="cold", budget_u=900, ttl_s=45, template="summary-v1")
        claimed, release, proof = threading.Event(), threading.Event(), threading.Event()
        booted = []
        claim, call, fenced = Channel.claim, Channel.call, self.s.fenced

        def park(channel, *args):
            claim(channel, *args)
            claimed.set()
            if not release.wait(6):
                raise TimeoutError("preboot release missing")

        def observe(channel, action, *args):
            if action == "boot":
                booted.append(True)
            return call(channel, action, *args)

        def delayed(db, session):
            return (session["box"] == parent or proof.is_set()) and fenced(db, session)

        with c.sandbox(**opts) as parent:
            c.pause(parent)
            with patch.object(Channel,"claim",park), patch.object(Channel,"call",observe), \
                    patch.object(self.s,"fenced",delayed):
                op = c.mutate(parent, "fork", opts)
                victim = op["resource"]
                try:
                    self.assertTrue(claimed.wait(8))
                    c.cancel(op["id"])
                finally:
                    release.set()
                limit = time.monotonic()+8
                while c.inspect(victim)["state"] != "QUARANTINE":
                    self.assertLess(time.monotonic(),limit)
                    time.sleep(.05)
                self.assertFalse(booted)
                self.assertEqual(c.poll(op["id"])["status"], "pending")
                self.assertEqual(c.usage(victim)["held_u"], 600)
                proof.set()
                self.s.sweep()
                with self.assertRaisesRegex(RuntimeError, "CANCELLED"):
                    c.wait(op, timeout_s=5)
            self.assertEqual(c.usage(victim)["held_u"], 0)
            self.assertEqual(c.inspect(victim)["state"], "TERMINATED")
            self.assertEqual(c.usage(parent)["held_u"], 600)
        self.assertFalse(self.s.checkpoints)

    def test_siblings(self):
        # Journey selects its 3-slot, 2-running-guest profile for this method name.
        from .microvm import Channel, local_group
        from .evidence import archive
        self.provision("siblings")
        key = self.owner.issue("siblings", "siblings", scopes=["run","read","files","stop","fork"])
        c = Client(key["token"], self.endpoint)
        view = Client(self.owner.issue("siblings","siblings",scopes=["read"])["token"], self.endpoint)
        opts = dict(task="siblings", budget_u=900, ttl_s=45, template="summary-v1")
        entered, loaded = threading.Barrier(3), threading.Barrier(3)
        allow, closing, drain = threading.Event(), threading.Event(), threading.Event()
        channels, roots = {}, {}
        call, close = Channel.call, Channel.close
        victim = None

        def delay(channel, action, data=None, timeout=15):
            if action != "boot" or data is None:
                return call(channel, action, data, timeout)
            pid = channel.process.cell_pid
            args = Path("/proc", str(pid), "cmdline").read_bytes().split(b"\0")
            root = Path(os.fsdecode(args[args.index(b"--guarded")+1]))
            with self.s.tx() as db:
                box = db.execute("SELECT box FROM vm_sessions WHERE scope=?", (local_group(pid),)).fetchone()[0]
            channels[box], roots[box] = channel, root
            entered.wait(8)
            reply = call(channel, action, data, timeout)
            self.assertGreater(reply["pids"], 0)
            loaded.wait(8)
            if not allow.wait(8):
                raise TimeoutError("awaiting cancellation")
            return reply

        def drain_after_checks(channel):
            try:
                if channel is channels.get(victim):
                    closing.set()
                    if not drain.wait(8):
                        raise TimeoutError("awaiting release")
            finally:
                close(channel)

        def value(box, last=False):
            command = ["last-result"] if last else ["json-summary","data.json"]
            return json.loads(list(c.run(box, command))[0]["data"])

        def edit(pair):
            box, n = pair
            c.write(box, "data.json", json.dumps([n]))
            return value(box)["sum"]

        def held():
            return c.request("GET","/balance")["held_u"]

        with c.sandbox(**opts) as parent:
            c.write(parent, "data.json", "[11]")
            baseline = value(parent)
            c.pause(parent)
            source = Path(self.s.checkpoints[parent]["root"])
            with patch.object(Channel, "call", delay), patch.object(Channel, "close", drain_after_checks):
                first = c.mutate(parent, "fork", opts)
                second = c.mutate(parent, "fork", dict(opts, budget_u=1100))
                survivor, victim = first["resource"], second["resource"]
                try:
                    entered.wait(10)
                    loaded.wait(10)
                    self.assertEqual(set(roots), {survivor, victim})
                    self.assertEqual(len({source, *roots.values()}), 3)
                    for root in roots.values():
                        self.assertTrue(root.is_dir())
                        self.assertFalse(any((root/name).exists() for name in ("memory","state")))
                    for name in ("memory","state"):
                        self.assertEqual((source/name).stat().st_nlink, 1)
                    with self.assertRaises(APIError) as refused:
                        view.cancel(second["id"])
                    self.assertEqual(refused.exception.status, 403)
                    retry = uid()
                    pending = c.cancel(second["id"], retry)
                    self.assertEqual(pending["status"], "pending")
                    self.assertEqual(c.cancel(second["id"], retry), pending)
                    allow.set()
                    self.assertTrue(closing.wait(5))
                    c.wait(first, timeout_s=4)
                    self.assertEqual(c.poll(second["id"])["status"], "pending")
                    self.assertEqual(c.usage(victim)["held_u"], 600)
                    self.assertEqual(held(), 1800)
                    self.assertTrue(roots[victim].is_dir())
                    with self.assertRaises(APIError) as busy:
                        c.resume(parent)
                    self.assertEqual(busy.exception.code, "FORK_BUSY")
                    self.assertEqual(value(survivor, True), baseline)
                finally:
                    allow.set()
                    drain.set()
                with self.assertRaisesRegex(RuntimeError, "CANCELLED"):
                    c.wait(second)
            self.assertFalse(roots[victim].exists())
            self.assertTrue(roots[survivor].is_dir())
            self.assertEqual(held(), 1200)
            self.assertEqual(c.inspect(victim)["state"], "TERMINATED")
            self.assertEqual(c.usage(victim)["held_u"], 0)
            with self.s.tx() as db:
                s = db.execute("SELECT * FROM vm_sessions WHERE box=?", (victim,)).fetchone()
                self.assertTrue(self.s.fenced(db, s))
                self.assertFalse(db.execute("SELECT 1 FROM files WHERE box=?", (victim,)).fetchone())
                self.assertEqual([tuple(r) for r in db.execute(
                    "SELECT delta_hold,delta_spent FROM movements WHERE box=? ORDER BY seq", (victim,))],
                    [(600,0),(-600,0)])
            replacement = c.fork(parent, **dict(opts, budget_u=1100))["resource"]
            try:
                self.assertEqual(value(replacement, True), baseline)
                with ThreadPoolExecutor(2) as pool:
                    self.assertEqual(list(pool.map(edit, [(survivor,21),(replacement,22)])), [21,22])
                self.assertEqual(held(), 1800)
                c.stop(survivor)
                self.assertFalse(roots[survivor].exists())
                self.assertEqual(held(), 1200)
                c.resume(parent)
                self.assertEqual(value(parent, True), baseline)
                self.assertEqual(value(parent)["sum"], 11)
                self.assertEqual(value(replacement)["sum"], 22)
            finally:
                c.stop(replacement)
        self.assertEqual(held(), 0)
        self.assertFalse(source.exists())
        self.assertFalse(self.s.checkpoints)
        boxes = [parent, survivor, victim, replacement]
        with self.s.tx() as db:
            self.assertEqual([self.s.budget(db,"box/"+b)["cap"] for b in boxes], [900,900,1100,1100])
            for box in boxes:
                v = db.execute("SELECT * FROM vm_sessions WHERE box=?", (box,)).fetchone()
                self.assertTrue(self.s.fenced(db, v))
                self.assertFalse(db.execute("SELECT 1 FROM files WHERE box=?", (box,)).fetchone())
                self.assertEqual(db.execute("SELECT count(*) FROM journal WHERE id=?", ("vm/"+box,)).fetchone()[0],
                                 int(box != victim))
        total = sum(c.usage(box)["spent_u"] for box in boxes)
        self.assertEqual(archive(self.s,"siblings",os.urandom(32))["net_u"], total)
