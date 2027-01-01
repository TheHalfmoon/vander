"""Private, opt-in Firecracker file-tree exercise and failure injection."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from .guest_volume import GuestVolumes, _expected

ORDERS = b"sku,quantity\nALPHA,3\nBETA,7\n"
INPUT = {"orders/input.csv":ORDERS,"resources/docs/readme.md":b"# Shipment\n",
         "resources/data.bin":bytes(range(256))}


class Volume(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = GuestVolumes(root/"data.db")
        self.addCleanup(self.store.close)
        self.store.create("lab","orders",1024)

    def test_invalid_tree(self):
        for changes in ({"../bad":b""}, {"a/b":b"","a":b""},{"a":b"x"*1025},
                        {"a":None},{"/absolute":b""},{"file.py/../../x":b""},
                        {str(i):b"a" for i in range(33)}):
            with self.assertRaises(ValueError):
                _expected({},changes,1024,"sync",1)
        with self.assertRaises(ValueError):
            _expected({},{"orders/input.csv":b"unexpected"},1024,"report",1)

    def test_directory_conversion(self):
        for old, edits in (({"a/b":b"old"},{"a/b":None,"a":b"new"}),
                           ({"a":b"old"},{"a/b":b"new","a":None})):
            with self.assertRaises(ValueError):
                _expected(old,edits,1024,"sync",1)
            empty = _expected(old,dict.fromkeys(old),1024,"sync",1)
            self.assertEqual(_expected(empty,{"a":b"new"},1024,"sync",1),{"a":b"new"})

    def test_owner_and_drift(self):
        with self.assertRaises(ValueError):
            self.store.read("other","orders")
        with self.assertRaises(ValueError):
            self.store.create("lab","other",True)
        with self.store.db:
            self.store.db.execute("UPDATE trees SET quota=2048")
        with self.assertRaises(ValueError):
            self.store.read("lab","orders")

    @unittest.skipUnless(os.getenv("VANDER_GUEST_VOLUME")=="1", "trusted KVM file exercise")
    def test_live(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root = Path(tmp)
            assets = Path(os.environ["VANDER_CELL_ASSETS"])
            scratch = root/"scratch"
            scratch.mkdir(mode=0o700)
            path = root/"db"
            store = GuestVolumes(path)
            store.create("lab","orders",1024)
            store.create("peer","other",1024)
            store.close()
            runner = ["systemd-run","--quiet","--user","--scope","-p","Delegate=yes",
                      "-p","RuntimeMaxSec=60s","-p","TimeoutStopSec=2s",sys.executable,"-B","-c"]
            bootstrap = """
import sys, os
from pathlib import Path
from unittest.mock import patch
from builds.guest_volume import GuestVolumes
from builds.test_guest_volume import INPUT
from lab import smoke
smoke.bounded_unit()
root, assets = map(Path,sys.argv[1:])
store = GuestVolumes(root/'db')
scope = smoke.delegated()
s = scope.__enter__()
def run(operation, edits, action="sync"):
    return store.apply(s, assets, root/'scratch', 'lab','orders',operation*32,edits,action)
"""
            crash = subprocess.run([*runner,bootstrap+"""
with patch.object(smoke,"clean",side_effect=lambda _: os._exit(41)):
    run("a",INPUT,"report")
""",root,assets],timeout=70)
            self.assertEqual(crash.returncode,41)
            stale = list(scratch.iterdir())
            self.assertEqual(len(stale),1)
            reopened = GuestVolumes(path)
            self.assertEqual(reopened.read("lab","orders"),{})
            self.assertEqual(reopened.db.execute("SELECT writer,epoch FROM volumes WHERE id='orders'").fetchone(),
                             (None,0))
            reopened.close()
            subprocess.run([*runner,bootstrap+"""
try:
    first = run("a",INPUT,"report")
    assert first["epoch"]==1 and first["used_bytes"]==sum(map(len,store.read("lab","orders").values()))
    assert run("a",INPUT,"report")==first
    assert store.read("lab","orders")["reports/order.json"]==b'{"quantity":10,"score":10}\\n'
    assert store.read("peer","other")=={}
    for call in (lambda:run("a",{}), lambda:run("b",{"x":b"a"*1024}),
                 lambda:store.apply(s,assets,root/'scratch','peer','orders','b'*32,{})):
        try:
            call()
        except ValueError:
            pass
        else:
            raise AssertionError("invalid operation accepted")
    store.close()
    store = GuestVolumes(root/'db')
    upgraded = run("b",{},"upgrade")
    assert upgraded["initrd"]!=first["initrd"]
    run("c",{"resources/docs/readme.md":None,"config/settings.json":b'{"ship":true}'},"report")
    saved = store.read("lab","orders")
    assert saved["reports/order.json"]==b'{"quantity":10,"score":20}\\n'
    assert saved["resources/data.bin"]==bytes(range(256))
    assert "resources/docs/readme.md" not in saved
    assert run("d",{},"rollback")["initrd"]==first["initrd"]
    final = run("e",{},"report")
    assert final["epoch"]==5
    assert store.read("lab","orders")["reports/order.json"]==b'{"quantity":10,"score":10}\\n'
finally:
    store.close()
    scope.__exit__(None,None,None)
""",root,assets],timeout=70,check=True)
            self.assertEqual(list(scratch.iterdir()),[])
