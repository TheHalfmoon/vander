"""Ordinary Linux fixture. Only approved checkout bytes enter the disposable installer."""
from contextlib import closing
from dataclasses import asdict, replace
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from distribution import manage
from . import test_provider
from .operator import Release, digest
from .rehearsal import Rehearsal, fetch


@unittest.skipUnless(sys.platform == "linux" and os.getuid() != 0, "unprivileged Linux")
class Local(unittest.TestCase):
    def setUp(self):
        fixture = self.f = test_provider.Offline()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.root/"host"/"database"
        self.witness = self.root/"vault"/"trusted"
        for folder in (self.db.parent, self.witness.parent):
            folder.mkdir(mode=0o700)
        self.operator = Rehearsal(self.db, self.witness, fixture.policy,
                                  tuple(map(test_provider.public, fixture.roots)), lambda _: True,
                                  lambda: fixture.now, trusted_until=750)
        self.head = self.delegate(fixture.grant, None)
        self.status, self.change = 200, {}
        self.requests = []
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                test.requests.append(self.path)
                paths = {f"/v1/{key}/123456789012/cell-a": item
                         for key, item in (("ec2",fixture.ec2), ("nova",fixture.nova))}
                if self.path not in paths:
                    self.send_error(404)
                    return
                obj = asdict(fixture.snapshot(paths[self.path]))
                obj["signature"] = obj["signature"].hex()
                obj.update(test.change)
                data = json.dumps(obj).encode()
                self.send_response(test.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = self.enterContext(HTTPServer(("127.0.0.1", 0), Handler))
        self.port = server.server_port
        thread = threading.Thread(target=server.serve_forever, args=(.03,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def delegate(self, grant, head):
        return self.operator.delegate(head, self.f.admin, grant,
                                      test_provider.sign(self.f.roots, grant.message()))

    def snapshot(self, name):
        return fetch(self.port, name, self.f.policy)

    def deploy(self, package, seq=1, source="ec2", rollback=None):
        release = Release(self.f.policy, seq, 490, 640, digest(package))
        signed = test_provider.sign(self.f.delegates, self.f.grant.update(release, rollback))
        self.head, result = self.operator.deploy(self.head, self.f.admin, self.snapshot(source),
                                                 release, package, signed, rollback_from=rollback)
        return result

    def test_transport(self):
        for name in ("ec2","nova"):
            self.assertEqual(self.snapshot(name).inventory(), self.f.ec2.inventory())
        self.assertEqual(self.requests, ["/v1/ec2/123456789012/cell-a", "/v1/nova/123456789012/cell-a"])
        with self.assertRaises(PermissionError):
            self.snapshot("other")
        self.status = 302
        with self.assertRaises(PermissionError):
            self.snapshot("ec2")
        self.status, self.change = 200, {"cpu": 3}
        with self.assertRaises(InvalidSignature):
            self.deploy(b"unused")
        self.change = {}
        self.f.nova = replace(self.f.nova, outbound=True)
        with self.assertRaisesRegex(PermissionError, "network boundary"):
            self.deploy(b"unused", source="nova")
        self.assertEqual(digest(self.witness.read_bytes()), self.head)

    def test_installer_refusal_and_interrupted_commit(self):
        with patch.object(manage, "install", side_effect=OSError("interrupted")), self.assertRaises(OSError):
            self.deploy(b"never installed")
        self.assertEqual(digest(self.witness.read_bytes()), self.head)
        self.assertEqual(list(self.db.parent.iterdir()), [self.db])
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from .rehearsal import transition, reconcile_receipt
        signer = Ed25519PrivateKey.generate()
        public = signer.public_key()
        held = self.root/"custodian"
        held.mkdir(mode=0o700)
        old = self.witness.read_bytes()
        def retain(scope,previous,data):
            self.assertEqual(previous,self.head)
            self.assertEqual(scope,self.f.op.scope)
            with closing(sqlite3.connect(held/"archive")) as db,db:
                db.execute("CREATE TABLE history(previous TEXT PRIMARY KEY,data BLOB,signature BLOB)")
                db.execute("INSERT INTO history VALUES(?,?,?)",(previous,data,
                    signer.sign(transition(scope,previous,digest(data)))))
        self.operator.retain = retain
        newer = replace(self.f.grant, epoch=2)
        with patch.object(self.operator,"_project",side_effect=InterruptedError), self.assertRaises(InterruptedError):
            self.delegate(newer, self.head)
        with self.assertRaisesRegex(PermissionError, "checkpoint"):
            self.delegate(newer, self.head)
        self.operator.retain = None
        del signer
        with closing(sqlite3.connect(held/"archive")) as db:
            data,sig = db.execute("SELECT data,signature FROM history WHERE previous=?",(self.head,)).fetchone()
        args = self.witness,self.f.op.scope,self.head,digest(data),sig,public
        self.witness.write_bytes(old)
        with self.assertRaisesRegex(PermissionError,"substitution"):
            reconcile_receipt(*args)
        with self.assertRaises(InvalidSignature):
            reconcile_receipt(*args[:3],digest(old),sig,public)
        self.witness.write_bytes(data)
        latest = reconcile_receipt(*args)
        self.delegate(replace(newer,epoch=3),latest)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT seq FROM events ORDER BY rowid").fetchall(), [(1,),(2,),(3,)])

    def test_inventory_expires_during_probe(self):
        self.f.ec2 = replace(self.f.ec2,observed=201)
        with patch("byoc.rehearsal._probe", side_effect=lambda *args:setattr(self.f,"now",502)):
            with self.assertRaisesRegex(PermissionError,"stale inventory"):
                self.deploy(b"fixture")
            self.assertEqual(digest(self.witness.read_bytes()),self.head)
            self.f.now = 500
            self.f.ec2 = replace(self.f.ec2,observed=490)
            self.deploy(b"fixture")
            self.f.now = 500
            self.f.ec2 = replace(self.f.ec2,observed=201)
            with self.assertRaisesRegex(PermissionError,"stale inventory"):
                self.operator.recover(self.head,self.f.admin,self.snapshot("ec2"))

    def test_post_install_expiry_and_key_loss(self):
        def expire(*args):
            self.f.now = 640
        with patch("byoc.rehearsal._probe", side_effect=expire), self.assertRaisesRegex(PermissionError, "inactive"):
            self.deploy(b"fixture")
        self.f.now = 500
        self.operator.key_available = lambda _: False
        with self.assertRaisesRegex(PermissionError, "key missing"):
            self.deploy(b"fixture")
        self.assertEqual(digest(self.witness.read_bytes()), self.head)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertFalse(db.execute("SELECT 1 FROM versions").fetchone())

    def test_install_rewind_and_withdrawal(self):
        files = {name:(manage.ROOT/name).read_bytes() for name in manage.REQUIRED.union(manage.ORIGINS)
                 | {name for name in manage.ALLOWED if name.startswith(("runner/","control/","distribution/"))}}
        path = self.root/"one.zip"
        manage.bundle(files, path)
        one = path.read_bytes()
        files["README.md"] += b"\nLocal second release\n"
        path = self.root/"two.zip"
        manage.bundle(files, path)
        two = path.read_bytes()
        first = self.deploy(one)
        self.assertEqual(first["action"], "bootstrap")
        self.assertEqual(first["plan"]["setup_args"], ["--mode","linux-dev","--workers","2","--slots","4"])
        old_db, old_checkpoint = self.db.read_bytes(), self.witness.read_bytes()
        self.assertEqual(self.deploy(two,2,"nova")["plan"], first["plan"])
        self.assertEqual(self.deploy(one,3,"nova",1)["action"], "rollback")
        backup = json.dumps({"scope":self.f.op.scope, "records":{"deleted":"x","kept":"y"}}).encode()
        self.head = self.operator.restore(self.head, self.f.admin, backup, digest(backup))
        self.head = self.operator.erase(self.head, self.f.admin, "deleted")
        self.db.write_bytes(old_db)
        snapshot = self.snapshot("ec2")
        self.assertEqual(self.operator.recover(self.head, self.f.admin, snapshot), 3)
        with self.assertRaisesRegex(PermissionError, "rollback"):
            self.deploy(two,2)
        self.head = self.operator.restore(self.head, self.f.admin, backup, digest(backup))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT * FROM records").fetchall(), [("kept","y")])
            self.assertEqual(db.execute("SELECT seq FROM versions ORDER BY seq").fetchall(), [(1,),(2,),(3,)])
        self.head = self.delegate(replace(self.f.grant,epoch=2,revoked=(digest(one),)), self.head)
        self.db.write_bytes(old_db)
        with self.assertRaisesRegex(PermissionError, "withdrawn"):
            self.operator.recover(self.head, self.f.admin, snapshot)
        self.witness.write_bytes(old_checkpoint)
        with self.assertRaisesRegex(PermissionError, "checkpoint"):
            self.operator.recover(self.head, self.f.admin, snapshot)
        self.witness.unlink()
        with self.assertRaises(FileNotFoundError):
            self.operator.recover(self.head, self.f.admin, snapshot)
