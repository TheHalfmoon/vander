from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest

from .policy import Edge, LIMIT, MIRROR, ORIGIN, REQUIRED, Workload


class TestDeny(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "policy.db"
        self.now = 0
        self.viewer = "user"
        self.w = Workload("org", "project", "task", "box", 1)
        self.evidence = dict.fromkeys(REQUIRED, True)
        self.edge = self.open()
        self.assertTrue(self.edge.admit(self.w, self.evidence))
        self.url = ORIGIN + "/" + self.w.key()

    def open(self):
        edge = Edge(self.path, lambda w, e: e == self.evidence,
                    lambda w, p, a: p == self.viewer, lambda: self.now)
        self.addCleanup(edge.db.close)
        return edge

    def view(self, token, **params):
        args = dict(w=self.w, principal="user", token=token, url=self.url, origin=ORIGIN, port=8080)
        return self.edge.preview(**{**args, **params})

    def grant(self):
        return self.edge.issue(self.w, "user")

    def test_preboot(self):
        for field in REQUIRED:
            for bad in (None, 1, False):
                self.assertFalse(self.edge.admit(replace(self.w, epoch=2), {**self.evidence, field: bad}))
        self.edge.verify = lambda w, e: 1
        self.assertFalse(self.edge.admit(replace(self.w, epoch=2), self.evidence))

    def test_ownership(self):
        self.assertIsNone(self.edge.issue(self.w, "other"))
        self.assertIsNone(self.edge.issue(self.w, "user", "execute"))
        for params in (dict(principal="foreign"), dict(w=replace(self.w, project="foreign")),
                       dict(w=replace(self.w, task="foreign")), dict(port=8081), dict(method="POST"),
                       dict(origin="https://control.invalid"), dict(url=self.url+"?key=wrong")):
            self.assertEqual(self.view(self.grant(), **params)[0], 404)
        token = self.grant()
        self.viewer = "changed"
        self.assertEqual(self.view(token)[0], 404)

    def test_single_use(self):
        token = self.grant()
        with ThreadPoolExecutor(8) as pool:
            replies = list(pool.map(self.view, [token]*12))
        self.assertEqual(sum(r[0] == 200 for r in replies), 1)
        self.assertTrue(all(dict(r[1])["Cache-Control"] == "private, no-store" for r in replies))
        self.assertTrue(all("Set-Cookie" not in dict(r[1]) for r in replies))

    def test_expire_revoke(self):
        token = self.grant()
        self.now += 30 * 10**9
        self.assertEqual(self.view(token)[0], 404)
        token = self.grant()
        self.edge.revoke(self.w)
        self.assertEqual(self.view(token)[0], 404)
        self.assertIsNone(self.grant())
        self.assertFalse(self.open().admit(self.w, self.evidence))

    def test_restore_shutdown(self):
        token = self.grant()
        newer = replace(self.w, epoch=2)
        self.assertTrue(self.edge.admit(newer, self.evidence))
        self.assertEqual(self.view(token)[0], 404)
        self.assertIsNone(self.grant())
        self.edge.shutdown()
        self.assertFalse(self.edge.admit(replace(newer, epoch=3), self.evidence))
        self.assertIsNone(self.edge.issue(newer, "user"))

    def package(self, target=MIRROR, addresses=("192.0.2.17",), redirect=False):
        token = self.edge.issue(self.w, "user", "package")
        return self.edge.package(self.w, "user", token, target, addresses, redirect)

    def test_destinations(self):
        for address in ("127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "fd00::1",
                        "::ffff:127.0.0.1", "192.0.2.18"):
            self.assertIsNone(self.package(addresses=(address,)))
            self.assertIsNone(self.package(addresses=("192.0.2.17", address)))
        for target in (MIRROR+"/other", MIRROR+"?secret=unused", "smtp://packages.vander.invalid"):
            self.assertIsNone(self.package(target))
        self.assertIsNone(self.package(redirect=True))
        self.assertIsNone(self.package(addresses=()))
        self.assertEqual(self.package(), b"synthetic package")

    def test_quota_survives_restore(self):
        self.edge.db.execute("INSERT INTO transfers VALUES(?,?)", (self.w.key(True), LIMIT-17))
        self.edge.db.commit()
        self.assertEqual(len(self.package()), 17)
        self.w = replace(self.w, epoch=2)
        self.assertTrue(self.edge.admit(self.w, self.evidence))
        self.assertIsNone(self.package())

    def test_no_secrets(self):
        canary = b"synthetic-do-not-log"*2
        self.edge._secret = self.edge._mirror._secret = canary
        token = self.grant()
        self.assertNotIn(canary, self.package())
        self.assertNotIn(canary, self.view(token)[2])
        self.assertIsNone(self.package(canary.decode()))
        self.assertNotIn(canary, self.path.read_bytes())
        self.assertNotIn(token.encode(), self.path.read_bytes())
        with self.assertRaises(sqlite3.IntegrityError):
            self.edge.db.execute("DELETE FROM audit")

    def test_issue_audit(self):
        for action in ("preview", "package"):
            self.assertIsNotNone(self.edge.issue(self.w, "user", action))
            self.assertIsNone(self.edge.issue(self.w, "other", action))
        self.assertIsNone(self.edge.issue(self.w, "user", "private-canary"))
        rows = self.edge.db.execute("SELECT event,allowed FROM audit WHERE event LIKE 'issue-%' ORDER BY id")
        self.assertEqual(list(rows), [("issue-preview", 1), ("issue-preview", 0),
                                      ("issue-package", 1), ("issue-package", 0),
                                      ("issue-invalid", 0)])
        self.assertNotIn(b"private-canary", self.path.read_bytes())

    def test_rate(self):
        for _ in range(60):
            self.assertIsNotNone(self.grant())
        self.assertIsNone(self.grant())
        self.now += 60 * 10**9
        self.assertIsNotNone(self.grant())

    def test_mirror_scope(self):
        import hmac
        mirror = self.edge._mirror
        nonce = mirror.challenge()
        proof = hmac.digest(self.edge._secret, nonce + self.w.key().encode(), "sha256")
        with self.assertRaises(PermissionError):
            mirror.read(replace(self.w, task="other"), proof)
        with self.assertRaises(PermissionError):
            mirror.read(self.w, proof)
        mirror._secret = b"rotated synthetic mirror key"
        self.assertIsNone(self.package())

    def test_audit_failure_denies(self):
        token = self.grant()
        self.edge.db.execute("PRAGMA query_only=ON")
        with self.assertRaises(sqlite3.OperationalError):
            self.view(token)
        self.edge.db.execute("PRAGMA query_only=OFF")
        self.assertEqual(self.view(token)[0], 404)
