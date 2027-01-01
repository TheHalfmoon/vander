"""Local process scheduling with real delegated KVM guests and guardian receipts."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest


def _serve(pipe, root, name):
    from .guest_dispatch import LocalScheduler, Worker
    offset = 0
    with closing(LocalScheduler(root,lambda: time.monotonic_ns()+offset)) as queue, \
            closing(Worker(queue,name,os.environ["VANDER_CELL_ASSETS"],spare=name=="spare")) as worker:
        if name=="one":
            for spare in (False,True):
                try:
                    with closing(Worker(queue,"duplicate",os.environ["VANDER_CELL_ASSETS"],spare=spare)):
                        raise AssertionError("duplicate worker process")
                except PermissionError:
                    pass
        pipe.send((worker.pid,worker.image))
        while True:
            op, key = pipe.recv()
            if op == "exit":
                return
            if op == "refresh":
                offset = key
                worker.heartbeat()
                pipe.send("fresh")
                continue
            if op == "age":
                offset = key
                pipe.send("aged")
                continue
            try:
                with worker.run(key) as result:
                    if op != "lose":
                        pipe.send(result)
                    while True:
                        command, _ = pipe.recv()
                        if command == "stop":
                            break
                        if command != "retry":
                            raise ValueError(command)
                        try:
                            with worker.run(key):
                                raise AssertionError("duplicate boot")
                        except PermissionError:
                            pipe.send("refused")
                pipe.send("stopped")
            except PermissionError:
                pipe.send("refused")


@unittest.skipUnless(sys.platform == "linux" and os.getenv("VANDER_CELL_ASSETS"),
                     "opt-in delegated KVM assets")
class Dispatch(unittest.TestCase):
    def setUp(self):
        from .guest_dispatch import LocalScheduler
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.offset = 0
        self.queue = self.enterContext(closing(LocalScheduler(self.root,self.clock)))
        self.peers = {}
        ctx = multiprocessing.get_context("spawn")
        for name in ("one","two","spare"):
            pipe, child = ctx.Pipe()
            process = ctx.Process(target=_serve,args=(child,self.root,name))
            process.start()
            child.close()
            self.peers[name] = process, pipe
            self.addCleanup(self.shutdown,process,pipe)
        reports = [self.receive(name,25) for name in self.peers]
        self.assertEqual(len({pid for pid,_ in reports}),3)
        self.assertEqual(len({image for _,image in reports}),1)
        self.image = reports[0][1]

    def clock(self):
        return time.monotonic_ns()+self.offset

    @staticmethod
    def shutdown(process, pipe):
        if process.is_alive():
            try:
                pipe.send(("exit",None))
            except BrokenPipeError:
                pass
            process.join(3)
        if process.is_alive():
            process.kill()
            process.join(3)
        process.close()
        pipe.close()

    def receive(self, name, timeout=12):
        pipe = self.peers[name][1]
        self.assertTrue(pipe.poll(timeout), name)
        return pipe.recv()

    def refresh(self):
        for name,(process,pipe) in self.peers.items():
            if process.is_alive():
                pipe.send(("refresh",self.offset))
                self.assertEqual(self.receive(name), "fresh")

    def test_dispatch(self):
        from .guest_dispatch import LocalScheduler
        q = self.queue
        self.refresh()
        with self.assertRaises(ValueError):
            q.submit("production","test",self.image,requirements=dict(
                guest_os="linux",arch="x86_64",vcpus=2,memory_mib=4096,gpus=0))
        q.submit("stale", "test", self.image)
        name, key = q.reserve()
        self.offset += 11*10**9
        self.peers[name][1].send(("age",self.offset))
        self.assertEqual(self.receive(name),"aged")
        self.assertEqual(q.reconcile(),[(name,key)])
        self.peers[name][1].send(("run",key))
        self.assertEqual(self.receive(name),"refused")
        q.release(name,key)
        self.refresh()
        for identity in ("a1","a2","b1"):
            q.submit(identity,identity[0],self.image)

        def reserve(_):
            with closing(LocalScheduler(self.root,self.clock)) as concurrent:
                return concurrent.reserve()

        with ThreadPoolExecutor(3) as threads:
            slots = [r for r in threads.map(reserve,range(3)) if r]
        self.assertCountEqual([name for name,key in slots],["one","two"])
        self.assertCountEqual([key.identity for name,key in slots],["a1","b1"])
        (lost, first),(healthy, second) = slots
        process, pipe = self.peers[lost]
        other = self.peers[healthy][1]
        pipe.send(("lose",first))
        other.send(("run",second))
        self.assertEqual(self.receive(healthy)["sum"],5)
        limit = time.monotonic()+10
        while q.db.execute("SELECT phase FROM dispatches WHERE id=?",(first.identity,)).fetchone() != ("observed",):
            self.assertLess(time.monotonic(),limit)
            time.sleep(.02)
        self.assertFalse(pipe.poll(.05))
        pipe.send(("retry",first))
        self.assertEqual(self.receive(lost),"refused")
        with self.assertRaises(PermissionError):
            q.release(lost,first)
        self.assertEqual(q.inventory.drain(lost),[(first.identity,)])
        process.kill()
        process.join(5)
        self.assertFalse(process.is_alive())
        self.assertIn((lost,first),q.reconcile())
        limit = time.monotonic()+10
        while True:
            try:
                q.release(lost,first,"replacement")
                break
            except PermissionError:
                self.assertLess(time.monotonic(),limit)
                time.sleep(.05)
        self.assertIsNone(q.reserve())
        other.send(("stop",None))
        self.assertEqual(self.receive(healthy),"stopped")
        q.release(healthy,second)
        with self.assertRaises(PermissionError):
            q.release(healthy,second)
        self.refresh()
        for expected in ("a2","replacement"):
            worker, launch = q.reserve()
            self.assertEqual(worker,healthy)
            self.assertEqual(launch.identity,expected)
            if expected == "replacement":
                self.assertEqual(launch.epoch,2)
            other.send(("run",launch))
            self.assertEqual(self.receive(healthy)["sum"],5)
            other.send(("stop",None))
            self.assertEqual(self.receive(healthy),"stopped")
            q.release(worker,launch)
        self.assertFalse(q.db.execute("SELECT 1 FROM allocations WHERE retired=0").fetchone())
        self.assertEqual(len(list(self.root.glob("*.fenced"))),4)
