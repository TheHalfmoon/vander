from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest

from builds.guest_volume import GuestVolumes
from control.store import Store, uid
from .domain import Anchor, recover, manifest


@unittest.skipUnless(sys.platform=="linux","Linux vault")
class Recovery(unittest.TestCase):
    def setUp(self):
        from control.vault import Vault
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = folder/"candidate"
        self.root.mkdir()
        self.authority = Anchor(folder/"authority")
        self.seed = self.authority.create()
        shutil.copyfile(self.authority.path,folder/"old-authority")
        root = self.root
        self.cell = root/"cell"
        self.vol = root/"vol"
        self.keys = root/"keys"
        store = Store(self.cell,uid())
        self.credentials = [uid() for _ in range(4)]
        self.clip = "f"*64
        with store.tx() as db:
            store.seed(db,"keep","kept","agent2","other",10000)
            db.executemany("INSERT INTO credentials VALUES(?,?,?,'read',900,0)",
                [(kid,uid(),"demo-task" if n==0 else "keep") for n,kid in enumerate(self.credentials)])
            db.execute("INSERT INTO members VALUES('kept','alice','owner')")
            db.execute("INSERT INTO bindings VALUES('kept','alice',?,'request')",(self.credentials[1],))
            store.audit(db,"recordings","clip-consent",self.clip)
        binding = dict(owner=dict(task="keep",project="kept",member="x"),
                       viewer=dict(task="keep",project="kept",member="y"))
        with closing(sqlite3.connect(self.keys)) as db,db:
            db.execute("CREATE TABLE clip(ref TEXT PRIMARY KEY, binding TEXT, secret BLOB)")
            db.execute("INSERT INTO clip VALUES(?,?,?)",(self.clip,json.dumps(binding),os.urandom(32)))
        with closing(GuestVolumes(self.vol)) as vol:
            for tenant,name in (("demo-org","removed"),("other","explicit"),("other","keep")):
                vol.create(tenant,name,1024)
                with vol.db:
                    vol._publish(tenant,name,1024,1,{"data":b"saved"})
        (root/"vault").mkdir(mode=0o700)
        self.vault = Vault(root/"vault")
        self.sid = uid()
        self.binding = '["keep","box",3,4,1000]'
        self.vault.register(self.sid,os.urandom(32),self.binding,1000,7)
        (self.vault.directory/(self.sid+".sleep")).write_bytes(b"example")
        self.digest = manifest(self.cell,self.vol,self.vault,[self.keys])
        shutil.copytree(root,folder/"backup")
        self.head = self.seed
        for row in (("organization","demo-org","demo-org"),("user","kept","alice"),
                    ("credential","other",self.credentials[2]),("volume","other","explicit"),
                    ("snapshot","other",self.sid),("recording","other",self.clip)):
            self.head = self.authority.erase(self.head,*row)
            self.assertEqual(self.authority.erase(self.head,*row),self.head)

    def restore(self, clips=None):
        return recover(self.authority,self.head,self.digest,self.cell,self.vol,self.vault,
                       [self.keys] if clips is None else clips)

    def verify(self):
        with closing(sqlite3.connect(self.cell)) as db:
            for kid in self.credentials[:3]:
                self.assertEqual(db.execute("SELECT digest,revoked FROM credentials WHERE id=?",
                    (kid,)).fetchone(),("erased/"+kid,1))
            self.assertEqual(db.execute("SELECT id FROM credentials WHERE revoked=0").fetchall(),
                             [(self.credentials[-1],)])
            self.assertIsNone(db.execute("SELECT 1 FROM members").fetchone())
        with closing(sqlite3.connect(self.keys)) as db:
            self.assertEqual(db.execute("SELECT secret FROM clip").fetchone(),(None,))
        with closing(GuestVolumes(self.vol)) as vol:
            self.assertEqual(vol.read("other","keep"),{"data":b"saved"})
            self.assertEqual(vol.db.execute("SELECT id FROM volumes").fetchall(),[("keep",)])
        with self.assertRaises(PermissionError):
            self.vault.authorize(self.sid,self.binding,900)
        self.assertFalse((self.vault.directory/(self.sid+".sleep")).exists())

    def test_restore(self):
        self.assertEqual(self.restore(),self.head)
        self.verify()
        shutil.copytree(self.root.parent/"backup",self.root,dirs_exist_ok=True)
        with self.assertRaisesRegex(ValueError,"manifest"):
            self.restore([])
        self.restore()
        self.verify()
        with closing(sqlite3.connect(self.authority.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM restorations").fetchone()[0],2)

    def test_swapped_volume_database(self):
        other = self.root.parent/"other"
        with closing(GuestVolumes(other)) as vol:
            vol.create("other","keep",1024)
        shutil.copyfile(other,self.vol)
        with self.assertRaisesRegex(ValueError,"manifest"):
            self.restore()
        self.assertEqual(len(self.vault.authorize(self.sid,self.binding,900)),32)

    def test_stale_authority(self):
        shutil.copyfile(self.root.parent/"old-authority",self.authority.path)
        with self.assertRaisesRegex(ValueError,"checkpoint lost"):
            self.restore()
