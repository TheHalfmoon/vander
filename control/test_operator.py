import hmac,json,tempfile,threading,unittest
from pathlib import Path
from http.server import HTTPServer,BaseHTTPRequestHandler
from .operator import provision,limit,drain,notify,Service
from .store import uid,Problem

class Ops(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s=Service(Path(tmp.name)/'db',uid())
        provision(self.s,'one','project','agent','org',200)

    def test_scopes(self):
        s=self.s
        with self.assertRaises(Problem):
            provision(s,'two','project','another','other-org',300)
        token=s.request('POST','/v1/keys',s.owner,dict(task='one',project='project',ttl_s=600,scopes=['run']),uid())[1]['token']
        s.request('POST','/v1/sandboxes',token,dict(task='one',ttl_s=600,budget_u=200,template='python-v1'),uid())
        with self.assertRaises(Problem):
            limit(s,'org/org',139)
        drain(s)
        limit(s,'org/org',0)
        with self.assertRaisesRegex(Problem,'AUTH'):
            s.request('GET','/v1/balance',token)

    def test_sweep_recovery(self):
        from unittest.mock import patch
        from .__main__ import Server
        with Server(self.s) as server:
            server.last=-10
            with patch.object(self.s,'sweep',side_effect=TimeoutError()):
                server.service_actions()
            with self.assertRaisesRegex(Problem,'RECONCILIATION_UNAVAILABLE'):
                server.admit()
            server.last=-10
            server.service_actions()
            server.admit()
            self.assertFalse(server.unhealthy)

    def test_redelivery(self):
        secret=uid()
        events=[]
        class Receiver(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_POST(self):
                raw=self.rfile.read(int(self.headers['Content-Length']))
                if hmac.compare_digest(self.headers['X-Vander-Signature'],hmac.digest(secret.encode(),raw,'sha256').hex()):
                    events.append(json.loads(raw)['id'])
                self.send_response(204 if len(events)>1 else 503)
                self.end_headers()
        with HTTPServer(('127.0.0.1',0),Receiver) as server:
            t=threading.Thread(target=server.serve_forever)
            t.start()
            try:
                with self.assertRaisesRegex(Problem,'RETRY'):
                    notify(self.s,server.server_port,secret)
                self.assertTrue(notify(self.s,server.server_port,secret))
                self.assertFalse(notify(self.s,server.server_port,secret))
                self.assertEqual(events,[events[0]]*2)
            finally:
                server.shutdown()
                t.join()

    def test_outbox_fencing(self):
        from .operator import compact
        from unittest.mock import patch
        s=self.s
        with s.tx() as db:
            event=db.execute('SELECT event FROM outbox').fetchone()['event']
            db.execute('INSERT INTO deliveries VALUES(?,?,?)',(event,'lost',int(s.clock())+60))
        self.assertFalse(notify(s,9999,uid()))
        with s.tx() as db:
            db.execute('UPDATE deliveries SET deadline=0')
        with patch('http.client.HTTPConnection') as client:
            def race(*args):
                self.assertFalse(notify(s,9999,uid()))
                with s.tx() as db:
                    db.execute("UPDATE deliveries SET token='other'")
            conn=client.return_value
            conn.request.side_effect=race
            conn.getresponse.return_value.status=204
            with self.assertRaisesRegex(Problem,'STALE'):
                notify(s,9999,uid())
            self.assertEqual(compact(s)['delivered'],0)
            with s.tx() as db:
                db.execute('UPDATE deliveries SET deadline=0')
            conn.request.side_effect=None
            self.assertTrue(notify(s,9999,uid()))
        self.assertEqual(compact(s)['delivered'],1)
        self.assertEqual(compact(s)['delivered'],0)
