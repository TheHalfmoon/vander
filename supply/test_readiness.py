from contextlib import closing
import sqlite3
import unittest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from control.incidents import SCHEMA
from runtime import test_deploy
from .readiness import audit, verify, inventory, digest, message


class PatchDrill(unittest.TestCase):
    def test_patch_return(self):
        fixture = test_deploy.DeploymentTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO incidents VALUES('demo','task','demo','spam','suspended')")
            def inspect(now=101):
                return audit(fixture.d, db, advisory="TEST-1", component=inventory()["components"][0],
                             due_ns=120, now_ns=now)
            self.assertIn("incident-review", inspect()["rehearsal_holds"])
            self.assertIn("recovery-drill", inspect()["rehearsal_holds"])
            fixture.test_complete_upgrade_and_revert()
            db.execute("UPDATE incidents SET state='reinstated'")
            self.assertIn("review-overdue", inspect(120)["rehearsal_holds"])
            record = inspect()
            self.assertEqual(record["production"], "HOLD")
            self.assertEqual(len(record["events"]), 17)
            signer = Ed25519PrivateKey.generate()
            checkpoint = digest(message(record))
            sig = signer.sign(message(record))
            public = signer.public_key()
            self.assertTrue(verify(record, sig, public, checkpoint))
            with self.assertRaises(InvalidSignature):
                verify(record, bytes(64), public, checkpoint)
            with self.assertRaises(PermissionError):
                verify(dict(record, production="go"), sig, public, checkpoint)
            for sql in ("DELETE FROM versions WHERE host='b'", "DELETE FROM versions",
                        "UPDATE versions SET owner='other'", "UPDATE versions SET boot='other' WHERE host='a'"):
                fixture.d.db.execute("SAVEPOINT missing")
                fixture.d.db.execute(sql)
                self.assertIn("rollout", inspect()["rehearsal_holds"])
                fixture.d.db.execute("ROLLBACK TO missing")
                fixture.d.db.execute("RELEASE missing")
            fixture.d.db.execute("DELETE FROM fleet_events WHERE revision=3")
            with self.assertRaises(PermissionError):
                inspect()
