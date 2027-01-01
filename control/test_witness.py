"""Opt-in real unprivileged Linux worker and operator recovery drill."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import jobs
from .recovery import Recovery
from .service import Service
from .store import Problem, uid


def children(pid):
    return [int(n) for n in Path(f"/proc/{pid}/task/{pid}/children").read_text().split()]


@unittest.skipUnless(os.environ.get("VANDER_RECOVERY_LINUX") == "1", "requires Linux worker")
class Supervisor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "test.db"
        if os.environ.get("VANDER_RECOVERY_PG") == "18":
            import psycopg
            schema = "witness_" + uid()
            with psycopg.connect("postgresql:///postgres") as conn:
                self.assertEqual(conn.info.server_version // 10000, 18)
                conn.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(schema)))
            path = "postgresql:///postgres?options=-csearch_path%3D" + schema
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key().public_bytes_raw()
        self.service = Service(path, uid(), mode="linux-dev")
        self.token = self.service.request("POST", "/v1/keys", self.service.owner, dict(
            task="demo-task", project="demo", ttl_s=3600, scopes=["run", "read", "stop", "files"]), uid())[1]["token"]
        self.create_box("demo-task")

    def create_box(self, task):
        box = self.service.request("POST", "/v1/sandboxes", self.token, dict(
            task=task, ttl_s=300, budget_u=500, template="python-v1"), uid())[1]["resource"]
        self.url = "/v1/sandboxes/" + box
        self.budget = "box/" + box

    def enqueue(self, name):
        return self.service.request("POST", self.url + "/commands", self.token,
                                    dict(argv=[name], timeout_s=3), uid(), '"1"')[1]["id"]

    def start(self):
        process = subprocess.Popen([sys.executable, "-B", "-m", "control.witness"],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(process.__exit__, None, None, None)
        config = dict(database=self.service.path, key=self.key.private_bytes_raw().hex())
        if hasattr(self.service, "dispatcher"):
            config["claimant"] = self.service.dispatcher.dsn
        process.stdin.write(json.dumps(config).encode())
        process.stdin.close()
        return process

    def result(self, process):
        self.assertEqual(process.wait(timeout=15), 0)
        return json.load(process.stdout)

    def test_normal(self):
        oid = self.enqueue("pwd")
        result = self.result(self.start())
        self.assertGreaterEqual(result.pop("adopted"), 0)
        self.assertEqual(result, dict(operation=oid, state="succeeded", exit=0))
        self.assertEqual(self.result(self.start()), dict(state="idle"))
        with self.service.job_tx(oid) as db:
            self.assertEqual(db.execute("SELECT count(*) n FROM samples WHERE id=?", (oid,)).fetchone()["n"], 1)
            self.assertEqual(db.execute("SELECT count(*) n FROM journal WHERE id=?", (oid,)).fetchone()["n"], 1)

    def active_runner(self, supervisor):
        until = time.monotonic() + 5
        while time.monotonic() < until:
            for pid in children(supervisor.pid):
                for child in children(pid):
                    cmd = Path(f"/proc/{child}/cmdline").read_bytes().decode().split("\0")
                    if cmd[0] != "/usr/bin/timeout" or "--ro-bind" not in cmd:
                        continue
                    workspace = Path(cmd[cmd.index("/workspace") - 1])
                    self.assertEqual(workspace.parent.parent, Path("/tmp"))
                    self.assertTrue(workspace.parent.name.startswith("vander-launch-"))
                    self.assertTrue(workspace.name.startswith("vander-"))
                    if not children(child):
                        continue
                    return pid, workspace
            time.sleep(.01)
        self.fail("worker never launched")

    def test_no_death_record(self):
        from .witness import recover_proof
        oid = self.enqueue("pwd")
        self.assertEqual(jobs.claim(self.service)[0], oid)
        with self.service.job_tx(oid) as db:
            db.execute("UPDATE jobs SET state='launched' WHERE id=?", (oid,))
            jobs.quarantine(self.service, db, oid)
        with self.assertRaisesRegex(Problem, "NO_WITNESS"):
            recover_proof(self.service, self.key, oid)

    def test_worker_disappearance(self):
        self.disappear()

    def disappear(self, admin=None):
        oid = getattr(self, "submit", self.enqueue)("wait")
        supervisor = self.start()
        pid, workspace = self.active_runner(supervisor)
        getattr(self, "after_launch", lambda: None)()
        if admin:
            import psycopg
            with psycopg.connect(admin) as db:
                changed = db.execute("""UPDATE dispatch.binding SET generation=gen_random_uuid()
                                      WHERE principal=%s""", (self.service.dispatcher.worker,))
                self.assertEqual(changed.rowcount, 1)
        else:
            fd = os.pidfd_open(pid)
            try:
                self.assertIn(pid, children(supervisor.pid))
                # Simulate an upload left behind by an abruptly killed runner.
                with (workspace / "upload.txt").open("x") as file:
                    file.write("scratch cleanup canary")
                signal.pidfd_send_signal(fd, signal.SIGKILL)
            finally:
                os.close(fd)
        if not admin:
            self.service.request("DELETE", self.url, self.token, key=uid())
            self.assertIsNone(jobs.claim(self.service))
        result = self.result(supervisor)
        self.assertFalse(workspace.parent.exists())
        self.assertEqual(result["state"], "quarantine")
        if admin:
            self.assertEqual(result["exit"], 70)
            self.service.request("DELETE", self.url, self.token, key=uid())
        else:
            self.assertEqual(result["exit"], -signal.SIGKILL)
            self.assertGreater(result["adopted"], 0)
        self.assertEqual(result["operation"], oid)
        restarted = Service(self.service.path, uid(), mode="linux-dev", bootstrap=False)
        recovery = Recovery(restarted, self.public)
        proof = result["proof"]
        with self.assertRaisesRegex(Problem, "WITNESS_SIGNATURE"):
            recovery.accept(oid, dict(proof, observed_at=proof["observed_at"] + 1))
        self.assertEqual(self.result(self.start()), dict(state="idle"))
        with restarted.job_tx(oid) as db:
            self.assertEqual(restarted.budget(db, self.budget)["held"], restarted.hold)
        from .witness import recover_proof
        self.assertEqual(recover_proof(restarted, self.key, oid), proof)
        with self.assertRaises(InvalidSignature):
            recover_proof(restarted, Ed25519PrivateKey.generate(), oid)
        if not hasattr(self.service, "dispatcher"):
            later = proof["observed_at"] + 31
            restarted.clock = lambda: later
            with self.assertRaisesRegex(Problem, "STALE_PROOF"):
                recovery.accept(oid, proof)
            with patch("control.witness.time.time", return_value=later):
                proof = recover_proof(restarted, self.key, oid)
            self.assertEqual(proof["observed_at"], later)
        receipt = recovery.accept(oid, proof)
        with self.assertRaisesRegex(Problem, "NOT_QUARANTINED"):
            recover_proof(restarted, self.key, oid)
        self.assertEqual(receipt["charged_u"], 0)
        self.assertEqual(recovery.accept(oid, proof), receipt)
        with restarted.job_tx(oid) as db:
            self.assertEqual(restarted.budget(db, self.budget)["held"], 0)
            self.assertFalse(db.execute("SELECT 1 FROM samples WHERE id=?", (oid,)).fetchone())
            self.assertFalse(db.execute("SELECT 1 FROM journal WHERE id=?", (oid,)).fetchone())
            self.assertEqual(db.execute("SELECT count(*) n FROM audit WHERE action='witness-stop' AND resource=?", (oid,)).fetchone()["n"], 1)
            self.assertEqual(db.execute("SELECT count(*) n FROM outbox WHERE event=?",
                                        (receipt["receipt"],)).fetchone()["n"], 1)

        return oid


def scoped_rotation(service, token, task, admin):
    return scoped_disappearance(service, token, task, admin)


def scoped_disappearance(service, token, task, admin=None, *, submit=None, after_launch=None):
    """Exercise the same crash and recovery with an installed PG dispatcher."""
    case = Supervisor("test_worker_disappearance")
    case.key = Ed25519PrivateKey.generate()
    case.public = case.key.public_key().public_bytes_raw()
    case.service, case.token = service, token
    try:
        case.create_box(task)
        if submit:
            case.submit = lambda name: submit(case.url, name)
        if after_launch:
            case.after_launch = after_launch
        return case.disappear(admin)
    finally:
        case.doCleanups()
