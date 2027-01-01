"""Run on Linux for the real unprivileged runner and on Windows for SQLite."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from . import jobs
from .__main__ import Server
from .grants import RenewableService
from .service import Service
from .store import Problem, day, uid


class Grants(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'cell'
        self.now = 1800000000
        self.owner = uid()
        self.s = self.open()
        self.key = self.issue(['read','run','stop','files','fork'])
        self.spec = dict(task='demo-task', template='python-v1', ttl_s=600, budget_u=200)

    def open(self, mode='simulation'):
        return RenewableService(self.path, self.owner, 250, clock=lambda: self.now, mode=mode)

    def issue(self, scopes):
        return self.s.request('POST', '/v1/keys', self.owner,
            dict(task='demo-task', project='demo', scopes=scopes, ttl_s=600), uid())[1]

    def create(self, budget=200):
        self.box = self.s.request('POST', '/v1/sandboxes', self.key['token'],
            dict(self.spec, budget_u=budget), uid())[1]['resource']
        self.url = '/v1/sandboxes/'+self.box

    def post(self, action='renew', rev=1, key=None, token=None):
        body = dict(argv=['pwd'], timeout_s=2) if action == 'commands' else None
        return self.s.request('POST', self.url+'/'+action, token or self.key['token'],
                              body, key or uid(), f'"{rev}"')[1]

    def snapshot(self, rev, held=140, spent=0):
        with self.s.tx() as db:
            b = self.s.getbox(db, self.box, 'demo-task')
            self.assertEqual(b['revision'], rev)
            rows = db.execute('SELECT held,spent FROM budgets').fetchall()
            self.assertEqual(len(rows), 8)
            self.assertEqual({tuple(r) for r in rows}, {(held,spent)})
            events = db.execute("""SELECT action,o.event FROM audit a LEFT JOIN outbox o ON o.event=a.id
                WHERE resource=? AND action LIKE 'grant/%'""", (self.box,)).fetchall()
            self.assertEqual(len(events), rev)
            self.assertTrue(all(r['event'] for r in events))
            active = db.execute('SELECT * FROM active_grants').fetchall()
            self.assertEqual(len(active), int(bool(held)))
            if held:
                self.assertEqual(active[0]['revision'], rev)
                return active[0]['deadline']

    def test_racing_renewals_lost_response_and_closed_replay(self):
        self.create()
        self.now += 4

        def attempt(key):
            try:
                return self.post(key=key)
            except Problem as error:
                return error.body['code']

        with ThreadPoolExecutor(8) as pool:
            keys = [uid() for _ in range(8)]
            results = list(pool.map(attempt, keys))
        self.assertEqual(results.count('REVISION'), 7)
        winner = next(i for i,r in enumerate(results) if isinstance(r, dict))
        until = self.snapshot(2)
        self.s = self.open()
        self.now += 2
        self.assertEqual(self.post(key=keys[winner]), results[winner])
        self.assertEqual(self.snapshot(2), until)
        with self.assertRaisesRegex(Problem, 'CONFLICT'):
            self.post(rev=2, key=keys[winner])
        self.post('pause', 2)
        self.assertEqual(self.post(key=keys[winner]), results[winner])
        self.snapshot(3, 0)
        self.post('resume', 3)
        self.snapshot(4)

    def test_previous_grant_expires_during_reservation(self):
        from unittest.mock import patch
        self.create()
        deadline = self.snapshot(1)
        self.now = deadline - 1
        reserve = self.s.reserve

        def delayed(*args):
            reserve(*args)
            self.now += 2

        with patch.object(self.s, 'reserve', delayed), self.assertRaisesRegex(Problem, 'WINDOW'):
            self.post()
        self.assertEqual(self.snapshot(1), deadline)
        self.s.sweep()
        self.snapshot(2, 0)

    def test_scope_owner_key_revocation_and_profile(self):
        self.create()
        with self.assertRaisesRegex(Problem, 'BACKEND_MISMATCH'):
            Service(self.path, self.owner)
        for token, reason in [(uid(), 'AUTH'), (self.issue(['read'])['token'], 'SCOPE'),
                              (self.issue(['run'])['token'], 'GRANT_OWNER')]:
            with self.assertRaisesRegex(Problem, reason):
                self.post(token=token)
        self.snapshot(1)
        self.s.request('DELETE', '/v1/keys/'+self.key['id'], self.owner, key=uid())
        self.snapshot(2, 0)
        with self.assertRaisesRegex(Problem, 'AUTH'):
            self.post()

    def test_crash_before_commit(self):
        self.create()
        key = uid()
        script = """
import json, os, sys
from control.grants import RenewableService
class Interrupted(RenewableService):
    def _publish(self, *args):
        super()._publish(*args)
        os._exit(43)
path,owner,now,args=json.load(sys.stdin)
Interrupted(path, owner, clock=lambda: now).request(*args)
"""
        data = [str(self.path), self.owner, self.now,
                ['POST', self.url+'/renew', self.key['token'], None, key, '"1"']]
        result = subprocess.run([sys.executable, '-B', '-c', script], input=json.dumps(data),
                                text=True, timeout=20, cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(result.returncode, 43)
        self.s = self.open()
        self.snapshot(1)
        with self.s.tx() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM movements').fetchone()[0], 1)
        self.post(key=key)
        self.snapshot(2)

    def test_rollover_after_lost_renewal(self):
        self.now = (self.now//86400+1)*86400-6
        self.key = self.issue(['run'])
        self.create()
        self.now += 2
        self.post()
        self.assertEqual(self.snapshot(2), self.now+4)
        old = day(self.now)
        self.now += 4
        self.s = self.open()
        self.s.sweep()
        self.s.sweep()
        self.snapshot(3, 0)
        with self.assertRaisesRegex(Problem, 'STATE'):
            self.post(rev=2)
        self.post('resume', 3)
        with self.s.tx() as db:
            for date, held in [(old,0), (day(self.now),140)]:
                self.assertEqual(self.s.budget(db,'period/demo-org/'+date)['held'], held)

    def test_denied_replacement_preserves_settlement(self):
        self.create(140)
        self.post('commands')
        with self.s.tx() as db:
            self.assertEqual(self.s.budget(db,'task/demo-task')['spent'], 12)
            self.assertEqual(self.s.getbox(db,self.box,'demo-task')['state'], 'PAUSED')
            self.assertTrue(db.execute("SELECT 1 FROM audit WHERE action='grant/denied/2/0/0'").fetchone())
        self.snapshot(2, 0, 12)

    def test_cli_signed_redelivery(self):
        self.create()
        secret = uid()
        received = []
        with self.s.tx() as db:
            db.execute("""UPDATE outbox SET delivered=1 WHERE event IN
                (SELECT id FROM audit WHERE action NOT LIKE 'grant/%')""")

        class Receiver(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers['Content-Length']))
                mac = hmac.digest(secret.encode(), raw, 'sha256').hex()
                if hmac.compare_digest(self.headers['X-Vander-Signature'], mac):
                    received.append(json.loads(raw))
                self.send_response(503 if len(received) == 1 else 204)
                self.end_headers()

        with HTTPServer(('127.0.0.1', 0), Receiver) as server:
            thread = Thread(target=server.serve_forever, args=(.01,))
            thread.start()
            try:
                for expected in (1, 0):
                    result = subprocess.run([sys.executable, '-B', '-m', 'control.operator',
                        '--renewable-grants', 'notify', str(server.server_port)],
                        env=dict(os.environ, VANDER_DB=str(self.path), VANDER_OWNER=self.owner,
                                 VANDER_BACKEND='simulation', VANDER_HOOK_SECRET=secret),
                        cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, expected, result.stderr)
                    if expected:
                        self.assertIn(b'RETRY', result.stderr)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(len(received), 2)
        self.assertEqual(received[0], received[1])
        self.assertEqual(received[0]['resource'], self.box)
        self.assertEqual(received[0]['action'], f'grant/issue/1/{self.now+30}/140')

    def test_http_renew(self):
        self.create()
        with Server(self.s) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                headers = {'Authorization':'Bearer '+self.key['token'], 'If-Match':'"1"',
                           'Idempotency-Key':uid()}
                results = []
                for _ in range(2):
                    conn = HTTPConnection('127.0.0.1', server.server_port, timeout=4)
                    try:
                        conn.request('POST', self.url+'/renew', headers=headers)
                        response = conn.getresponse()
                        results.append(json.loads(response.read()))
                        self.assertEqual(response.status, 202, results)
                    finally:
                        conn.close()
                self.assertEqual(*results)
                self.snapshot(2)
            finally:
                server.shutdown()
                thread.join()

    def test_lease_expires_during_settlement(self):
        from unittest.mock import patch
        self.path = self.path.with_name('delayed')
        self.s = self.open('linux-dev')
        self.key = self.issue(['run','files','read','stop'])
        self.create()
        self.now += 24
        op = self.post('commands')
        claimed = jobs.claim(self.s)
        settle = self.s.settle

        def delayed(*args):
            settle(*args)
            self.now += 1

        def runner(*args, **kwargs):
            # Launch inside the window, then inject a slow worker and a late commit.
            self.now += 4
            return dict(cpu_us=500000, wall_us=600000, peak_kib=1024, exit_code=0)

        with patch.object(self.s, 'settle', delayed):
            jobs.execute(self.s, claimed=claimed, runner=runner)
        with self.s.tx() as db:
            self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(op['id'],)).fetchone()[0],
                             'quarantine')
            self.assertEqual(db.execute('SELECT count(*) FROM samples').fetchone()[0], 0)
            budget = self.s.budget(db, 'box/'+self.box)
            self.assertEqual((budget['held'],budget['spent']), (140,0))

    @unittest.skipUnless(sys.platform == 'linux', 'Linux development runner')
    def test_real_worker_settlement_and_deadline(self):
        self.path = self.path.with_name('linux')
        self.s = self.open('linux-dev')
        self.key = self.issue(['run','files','read','stop'])
        self.create()
        op = self.post('commands')
        self.assertTrue(jobs.execute(self.s))
        with self.s.tx() as db:
            self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(op['id'],)).fetchone()[0],
                             'succeeded')
            spent = self.s.budget(db, 'box/'+self.box)['spent']
        self.now = self.snapshot(2, spent=spent)-3
        self.post('commands', 2)
        self.assertIsNone(jobs.claim(self.s))
        self.now += 3
        self.s.sweep()
        self.snapshot(3, 0, spent)
