"""Deterministic cgroup teardown and opt-in abrupt replacement loss on Linux."""
from contextlib import closing
import errno
import json
import os
from pathlib import Path
import select
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from clients.vander import Client
from . import test_microvm, test_sleep
from .store import uid


@unittest.skipUnless(sys.platform == "linux", "Linux cgroups")
class Teardown(unittest.TestCase):
    def test_disappearing_files(self):
        from .microvm import BOOT, gone
        group = "/user.slice/user-123.slice/user@123.service/app.slice/run-p111-i222.scope"
        boot = BOOT.read_text().strip()
        for transient in (errno.ENODEV, errno.ENXIO, errno.ENOENT):
            for occupied in (0, 1):
                with self.subTest(transient=transient, occupied=occupied), \
                     patch.object(Path, "read_text", side_effect=[boot, OSError(transient, "vanished"),
                                                                  f"populated {occupied}\n"]), \
                     patch.object(Path, "stat", return_value=os.stat("/proc/self/status")):
                    self.assertEqual(gone(boot, group), not occupied)

    def test_uncertain_is_not_fenced(self):
        from .microvm import BOOT, gone
        group = "/user.slice/user-123.slice/user@123.service/app.slice/run-p111-i222.scope"
        boot = BOOT.read_text().strip()
        with patch.object(Path, "read_text", side_effect=[boot]+[OSError(errno.ENODEV,"gone")]*12), \
             patch.object(Path, "stat", return_value=os.stat("/proc/self/status")):
            self.assertFalse(gone(boot, group))
        with patch.object(Path, "read_text", side_effect=[boot, PermissionError(errno.EACCES,"denied")]):
            with self.assertRaises(PermissionError):
                gone(boot, group)


@unittest.skipUnless(sys.platform == "linux", "Linux replacement controller")
class WakeAuthorization(unittest.TestCase):
    def test_owner_expired_at_ack(self):
        self.check_ack("expiry")

    def test_owner_revoked_at_ack(self):
        self.check_ack("revocation")

    def test_distinct_valid_actor_at_ack(self):
        self.check_ack(None)

    def check_ack(self, fault):
        from . import sleep
        from .microvm import SCHEMA
        db = self.enterContext(closing(sqlite3.connect(":memory:")))
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA + """
            CREATE TABLE tasks(id,org);
            CREATE TABLE boxes(id,state,revision,touched,task,expires);
            INSERT INTO boxes VALUES('box','PAUSED',2,0,'task',150);
            CREATE TABLE frozen(box,sid,binding,consuming);
            INSERT INTO vm_sessions VALUES('box','owner','epoch','boot','scope',1);
            INSERT INTO vm_guardians VALUES('box',X'00');
            CREATE TABLE sleepers(box);
            CREATE TABLE credentials(id,expires,revoked);
            INSERT INTO credentials VALUES('owner',110,0),('actor',150,0);
            CREATE TABLE jobs(id,box,actor,state,deadline,payload,reason);
            INSERT INTO jobs VALUES('job','box','actor','queued',150,NULL,NULL);
            CREATE TABLE operations(id,action,frames);
            INSERT INTO operations VALUES('job','resume','[]');
        """)
        box = db.execute("SELECT * FROM boxes").fetchone()
        db.execute("INSERT INTO frozen VALUES('box','snapshot',?,0)", (sleep.metadata(db,box,2),))
        vm = Mock()
        vm.tx.return_value = db
        vm.clock.return_value = 109
        vm.guard, vm.threads = threading.Lock(), {}
        vm.fenced.return_value = True
        vm._advance.return_value = dict(cpu=0,elapsed=0)
        channel = vm.next_channel.return_value
        channel.bind.return_value = "replacement"

        def boot(action, ref, timeout):
            if fault == "expiry":
                vm.clock.return_value = 110
            if fault == "revocation":
                with db:
                    db.execute("UPDATE credentials SET revoked=1 WHERE id='owner'")
            return dict(cpu_us=1,elapsed_us=1)

        channel.call.side_effect = boot
        with patch.object(sleep.portable,"restore"), patch.object(sleep,"record") as record:
            sleep.DurableVM._restore(vm,"box")
        channel.call.assert_called_once()
        channel.close.assert_called_once()
        state = tuple(db.execute("SELECT state,revision FROM boxes").fetchone())
        if fault:
            self.assertEqual(state, ("PAUSED",2))
            self.assertEqual(db.execute("SELECT state FROM jobs").fetchone()[0], "queued")
            self.assertEqual(db.execute("SELECT consuming FROM frozen").fetchone()[0], 1)
            vm._advance.assert_not_called()
            vm._forget.assert_not_called()
            vm.drive.assert_not_called()
            record.assert_not_called()
            vm.audit.assert_any_call(db,"supervisor","wake-failure/FENCED","box")
            vm.recover.assert_called_once()
            sleep.DurableVM.recover(vm,db,box)
            self.assertEqual(tuple(db.execute("SELECT state,reason FROM jobs").fetchone()), ("failed","EXPIRED"))
            vm.finish.assert_called_once()
        else:
            self.assertEqual(state, ("READY",3))
            self.assertEqual(db.execute("SELECT state FROM jobs").fetchone()[0], "succeeded")
            vm.drive.assert_called_once()


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_CELL_ASSETS"), "trusted KVM fixture")
class Sibling(unittest.TestCase):
    # This test name also selects the existing 2-worker, 3-slot fixture.
    setUp = test_microvm.Journey.setUp
    provision = test_microvm.Journey.provision

    def test_restore_loss(self):
        from .microvm import Channel, CG, local_group
        self.provision("midway")
        token = self.owner.issue("midway","midway",scopes=["run","read","files","stop","fork"])
        c = Client(token["token"], self.endpoint)
        spec = dict(task="midway",budget_u=900,ttl_s=45,template="summary-v1")
        original = Channel.call
        observed = []

        def disconnect(channel, action, data=None, timeout=15):
            if action != "boot" or data is None:
                return original(channel, action, data, timeout)
            p = channel.process
            group = local_group(p.cell_pid)
            roots = CG / group.lstrip("/") / "firecracker/cgroup.procs"
            frame = json.dumps(dict(action=action, data=data)).encode()+b"\n"
            self.assertEqual(p.stdin.write(frame),len(frame))
            limit = time.monotonic()+5
            while time.monotonic()<limit:
                try:
                    if any(Path("/proc",pid,"comm").read_text().strip()=="firecracker"
                           for pid in roots.read_text().split()):
                        self.assertFalse(select.select([p.stdout],[],[],0)[0])
                        p.stdin.close()  # Real guardian EOF during sibling restore.
                        observed.append(True)
                        raise ConnectionAbortedError("lost controller pipe")
                except FileNotFoundError:
                    pass
                time.sleep(.005)
            self.fail("no sibling restore process")

        with c.sandbox(**spec) as parent:
            c.write(parent, "data.json", "[11]")
            first = list(c.run(parent,["json-summary","data.json"]))[0]["data"]
            c.pause(parent)
            survivor = c.fork(parent,**spec)["resource"]
            try:
                with patch.object(Channel, "call", disconnect):
                    op = c.mutate(parent,"fork",spec)
                    with self.assertRaisesRegex(RuntimeError,"VM_INTERRUPTED"):
                        c.wait(op)
                self.assertEqual(observed,[True])
                self.assertEqual(c.usage(op["resource"])["held_u"],0)
                self.assertEqual(c.request("GET","/balance")["held_u"],1200)
                with self.s.tx() as db:
                    session = db.execute("SELECT * FROM vm_sessions WHERE box=?",(op["resource"],)).fetchone()
                    self.assertTrue(self.s.fenced(db,session))
                self.assertEqual(list(c.run(survivor,["last-result"]))[0]["data"],first)
                replacement = c.fork(parent,**spec)["resource"]
                try:
                    self.assertEqual(list(c.run(replacement,["last-result"]))[0]["data"],first)
                finally:
                    c.stop(replacement)
            finally:
                c.stop(survivor)
        self.assertEqual(c.request("GET","/balance")["held_u"],0)
        self.assertFalse(self.s.checkpoints)


def _replace():
    """Disposable controller. Enqueue one manual resume and wait for test parent."""
    from .sleep import DurableVM
    path, owner, token, box, rev = json.loads(sys.stdin.readline())
    with closing(DurableVM(path, owner, mode="firecracker-dev", assets=os.environ["VANDER_CELL_ASSETS"])) as s:
        ticket = s.request("POST", "/v1/sandboxes/"+box+"/resume", token, {}, uid(), f'"{rev}"')[1]
        print(ticket["id"], flush=True)
        sys.stdin.readline()


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_CELL_ASSETS"), "trusted KVM fixture")
class Wake(unittest.TestCase):
    controller = test_sleep.Sleep.controller

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path, self.owner = Path(tmp.name)/"cell", uid()

    def seed(self, endpoint):
        token = Client(self.owner, endpoint).issue("demo", "demo-task")["token"]
        c = Client(token, endpoint)
        box = c.wait(c.create("demo-task", 1500))["resource"]
        c.write(box, "data.json", "[7,9]")
        before = list(c.run(box, ["json-summary", "data.json"]))[0]["data"]
        return token, box, before

    def check_charges(self, s, c, box, count):
        from .evidence import archive
        self.assertEqual(c.inspect(box)["state"], "TERMINATED")
        usage = c.usage(box)
        self.assertEqual(usage["held_u"], 0)
        self.assertEqual(archive(s,"demo-task",os.urandom(32))["net_u"], usage["spent_u"])
        with s.tx() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM journal WHERE id=?", ("vm/"+box,)).fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM frozen").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM vm_samples WHERE action='restart'").fetchone()[0], count)
            self.assertEqual(db.execute("SELECT sequence FROM vm_sessions").fetchone()[0], 1)

    def test_repeated_wake_stop_during_teardown(self):
        with self.controller() as (s, endpoint):
            s.idle = 30
            token, box, before = self.seed(endpoint)
            c = Client(token, endpoint)
            for _ in range(3):
                c.pause(box)
                self.assertEqual(c.usage(box)["held_u"], 600)
                c.resume(box)
                self.assertEqual(list(c.run(box, ["last-result"]))[0]["data"], before)
            original = Path.read_text
            faults = []

            def vanish(path, *args, **kwargs):
                if path.name == "cgroup.events" and not faults:
                    faults.append(True)
                    raise OSError(errno.ENODEV, "scope retired during read")
                return original(path, *args, **kwargs)

            with patch.object(Path, "read_text", vanish):
                c.stop(box)
            self.assertEqual(faults, [True])
            self.check_charges(s, c, box, 3)

    def test_cancel_at_boot_ack(self):
        from .microvm import Channel
        with self.controller() as (s, endpoint):
            s.idle = 30
            token, box, before = self.seed(endpoint)
            c = Client(token, endpoint)
            s.idle = 0
            limit = time.monotonic()+10
            while c.inspect(box)["state"] != "PAUSED":
                self.assertLess(time.monotonic(), limit)
                time.sleep(.05)
            s.idle = 30
            boot, release = threading.Event(), threading.Event()
            call = Channel.call

            def delay(channel, action, *args):
                reply = call(channel, action, *args)
                if action == "boot":
                    boot.set()
                    if not release.wait(5):
                        raise TimeoutError("cancellation missing")
                return reply

            closing, drain = threading.Event(), threading.Event()
            close = Channel.close

            def wait_for_drain(channel):
                closing.set()
                try:
                    if not drain.wait(6):
                        raise TimeoutError("drain release missing")
                finally:
                    close(channel)

            from clients.vander import APIError
            with patch.object(Channel, "call", delay), patch.object(Channel, "close", wait_for_drain):
                op = c.start(box, ["last-result"], 2)
                try:
                    self.assertTrue(boot.wait(12))
                    c.cancel(op["id"])
                    release.set()
                    self.assertTrue(closing.wait(4))
                    self.assertEqual(c.poll(op["id"])["status"],"pending")
                    with self.assertRaises(APIError) as busy:
                        c.start(box, ["last-result"], 2)
                    self.assertEqual((busy.exception.status,busy.exception.code),(409,"BUSY"))
                    self.assertEqual(c.usage(box)["held_u"],600)
                finally:
                    release.set()
                    drain.set()
                with self.assertRaisesRegex(RuntimeError, "CANCELLED"):
                    c.wait(op)
            self.assertEqual(c.inspect(box)["state"], "PAUSED")
            self.assertEqual(c.usage(box)["held_u"], 600)
            self.assertEqual(list(c.run(box, ["last-result"]))[0]["data"], before)
            c.stop(box)
            self.check_charges(s, c, box, 1)

    def test_controller_sigkill_during_restore(self):
        from .microvm import CG, gone
        with self.controller() as (s, endpoint):
            s.idle = 30
            token, box, before = self.seed(endpoint)
            c = Client(token, endpoint)
            c.pause(box)
            rev = c.inspect(box)["revision"]
        with subprocess.Popen([sys.executable, "-B", "-c",
                               "from control.test_wake_recovery import _replace; _replace()"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
            try:
                print(json.dumps([str(self.path), self.owner, token, box, rev]), file=child.stdin, flush=True)
                self.assertTrue(select.select([child.stdout], [], [], 12)[0])
                oid = child.stdout.readline().strip()
                self.assertRegex(oid, r"^[0-9a-f]{32}$")
                limit = time.monotonic()+10
                with closing(sqlite3.connect(self.path)) as db:
                    while time.monotonic()<limit:
                        row = db.execute("""SELECT boot,scope,epoch FROM vm_sessions JOIN frozen USING(box)
                            WHERE consuming=1""").fetchone()
                        if row:
                            boot, scope, epoch = row
                            try:
                                pids = (CG / scope.lstrip("/") / "firecracker/cgroup.procs").read_text().split()
                                if any(Path("/proc",pid,"comm").read_text().strip()=="firecracker" for pid in pids):
                                    child.kill()
                                    break
                            except FileNotFoundError:
                                pass
                        time.sleep(.005)
                    else:
                        self.fail("replacement VMM never observed")
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)
            self.assertEqual(child.returncode, -signal.SIGKILL)
        receipt = Path(str(self.path)+".fences") / (epoch+".fenced")
        limit = time.monotonic()+10
        while not receipt.exists() and time.monotonic()<limit:
            time.sleep(.05)
        self.assertTrue(receipt.exists())
        self.assertTrue(gone(boot,scope))
        with self.controller() as (s, endpoint):
            s.idle = 30
            c = Client(token, endpoint)
            self.assertEqual(c.poll(oid)["error"], "WAKE_INTERRUPTED")
            self.assertEqual(c.usage(box)["held_u"], 600)
            self.assertEqual(c.inspect(box)["state"], "PAUSED")
            c.resume(box)
            self.assertEqual(list(c.run(box, ["last-result"]))[0]["data"], before)
            c.stop(box)
            self.check_charges(s, c, box, 1)
