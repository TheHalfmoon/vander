import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock

from runtime import adapter
from runtime.fleet import Cell, Pool, fair_order
from runtime.meter import Window, read_cpu


class Runtime(unittest.TestCase):
    def test_quarantine(self):
        launch = adapter.Launch("id", 3, "boot")
        self.assertEqual(adapter.reconcile(launch, [launch]), "ADOPT")
        self.assertEqual(adapter.reconcile(launch, [], True), "RETIRED")
        for evidence in ([], [launch,launch], [adapter.Launch("id",2,"boot")]):
            self.assertEqual(adapter.reconcile(launch, evidence), "QUARANTINE")
        self.assertEqual(adapter.reconcile(launch, [launch], True), "QUARANTINE")

    def test_locked(self):
        self.assertNotIn("network-interfaces", adapter.cold_config())
        with self.assertRaises(PermissionError):
            adapter.launch(approved=True)

    def test_inspection(self):
        ctrl = MagicMock()
        reply = ctrl.return_value.getresponse.return_value
        reply.status = 200
        reply.read.return_value = b'{"id":"box","state":"Running"}'
        self.assertEqual(adapter.inspect("local", ctrl), ("box","Running"))
        ctrl.return_value.request.assert_called_once_with("GET","/")
        reply.status = 500
        with self.assertRaises(ConnectionError):
            adapter.inspect("local", ctrl)
        self.assertEqual(ctrl.return_value.close.call_count, 2)


class Meter(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.now = 0
        self.stop = MagicMock(return_value=True)
        self.window = self.create()
        self.window.arm("b", "boot", 1, 1, 0, 900)

    def create(self):
        w = Window(self.dir/"events.db",self.stop,lambda:self.now)
        self.addCleanup(w.close)
        return w

    def test_samples_and_replay(self):
        self.now = 500_000_000
        self.assertEqual(self.window.tick(lambda:1000), ("b",1,1,1,500000,100,2048000000))
        self.now = 5_000_000_000
        self.assertIsNone(self.window.tick(lambda:1010))
        self.stop.assert_called_once()
        recovered = self.create()
        self.assertEqual(recovered.db.execute("SELECT cpu_us FROM samples").fetchone(),(100,))
        with self.assertRaises(ValueError):
            recovered.arm("b","boot",1,1,self.now,1000)
        recovered.arm("b","boot",2,1,self.now,1000)

    def test_restart_does_not_reissue(self):
        with self.assertRaises(ValueError):
            self.create().arm("b","newboot",2,1,0,0)

    def test_clock_reversal(self):
        self.now = -1
        with self.assertRaises(ValueError):
            self.window.tick(lambda:900)
        self.stop.assert_called_once()

    def test_missing_meter(self):
        with self.assertRaises(FileNotFoundError):
            self.window.tick(lambda:read_cpu(self.dir))
        self.stop.assert_called_once()

    def test_regression(self):
        (self.dir/"cpu.stat").write_text("usage_usec 899\nuser_usec 501\n")
        self.assertEqual(read_cpu(self.dir),899)
        with self.assertRaises(ValueError):
            self.window.tick(lambda:read_cpu(self.dir))
        self.stop.assert_called_once()

    def test_gap(self):
        self.now = 1_000_000_001
        with self.assertRaises(ValueError):
            self.window.tick(lambda:900)
        self.stop.assert_called_once()

    def test_timer_without_ticks(self):
        self.window.fence()
        self.stop.reset_mock()
        self.now = 4_950_000_000
        self.window.arm("b","boot",2,1,0,0)
        self.window.timer.join(timeout=1)
        self.stop.assert_called_once()
        self.window.fence()
        self.stop.assert_called_once()


class Fleet(unittest.TestCase):
    def setUp(self):
        self.pool = Pool([Cell(name,16,131072,"physical",spare=name=="c") for name in "abc"])

    def test_reserves(self):
        results = [self.pool.place(i,i,"physical",i) for i in range(10)]
        self.assertEqual(results.count("a"),5)
        self.assertEqual(results.count("b"),5)
        with self.assertRaises(RuntimeError):
            self.pool.place(11,11,"physical",10)

    def test_drain(self):
        name = self.pool.place("id","org","physical",0)
        self.pool.drain(name)
        self.assertNotEqual(name,self.pool.place("id2","org","physical",2))
        with self.assertRaises(RuntimeError):
            self.pool.release("id",stopped=False)
        self.pool.release("id",stopped=True)
        with self.assertRaises(ValueError):
            self.pool.place("id","org","physical",4)
        self.pool.drain("c")
        with self.assertRaises(RuntimeError):
            self.pool.place("id3","other","physical",5)

    def test_concurrent(self):
        with ThreadPoolExecutor(8) as pool:
            result = list(pool.map(lambda _:self.pool.place("id","org","physical",0),range(100)))
        self.assertEqual(len(set(result)),1)
        self.assertEqual(self.pool.revision,1)
        with self.assertRaises(ValueError):
            self.pool.place("new","org","physical",0)
        with self.assertRaises(ValueError):
            self.pool.place("id","other","physical",1)

    def test_round_robin(self):
        self.assertEqual(list(fair_order([("a",1),("a",2),("b",3)])),
                         [("a",1),("b",3),("a",2)])
