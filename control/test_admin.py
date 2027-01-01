import tempfile,unittest
from pathlib import Path
from .store import uid,Problem
from .service import Service

class Catalog(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s=Service(Path(tmp.name)/'db',uid())

    def add(self,path,**data):
        return self.s.request('POST','/v1/'+path,self.s.owner,data,uid())[1]

    def test_tree(self):
        for org in ('first','second'):
            self.add('organizations',org=org,cap_u=1000)
        self.add('projects',org='first',project='example',cap_u=800)
        args=dict(project='example',task='job',agent='runner',cap_u=700)
        with self.assertRaisesRegex(Problem,'PROJECT'):
            self.add('tasks',org='second',**args)
        from .operator import provision
        with self.assertRaisesRegex(Problem,'CONFLICT'):
            provision(self.s,'orphan','example','other','second',700)
        self.add('tasks',org='first',**args)
        with self.assertRaisesRegex(Problem,'CONFLICT'):
            self.add('tasks',org='first',**args)
        token=self.s.request('POST','/v1/keys',self.s.owner,
            dict(project='example',task='job',scopes=['read'],ttl_s=300),uid())[1]['token']
        self.assertEqual(self.s.request('GET','/v1/system',token)[1]['org'],'first')
        with self.assertRaisesRegex(Problem,'SCOPE'):
            self.s.request('POST','/v1/organizations',token,dict(org='other',cap_u=700),uid())

    def test_replay(self):
        origin=uid()
        def run(cap):
            return self.s.request('POST','/v1/organizations',self.s.owner,dict(org='one',cap_u=cap),origin)
        self.assertEqual(run(250),run(250))
        with self.assertRaisesRegex(Problem,'CONFLICT'):
            run(300)
        with self.assertRaisesRegex(Problem,'BUDGET'):
            self.add('projects',org='one',project='new',cap_u=251)

    def test_statement(self):
        import os,threading
        from .__main__ import Server
        from .evidence import verify
        from clients.vander import Client,APIError
        secret=os.urandom(32)
        with Server(self.s,statement_key=secret) as server:
            thread=threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url='http://127.0.0.1:'+str(server.server_port)
                owner=Client(self.s.owner,url)
                for path,body in [('organizations',dict(org='one')),('projects',dict(org='one',project='foo')),
                                  ('tasks',dict(org='one',project='foo',task='sample',agent='sample'))]:
                    self.add(path,**body,cap_u=1000)
                c=Client(owner.issue('foo','sample')['token'],url)
                path='/tasks/sample/statement'
                with c.sandbox(task='sample',budget_u=500):
                    with self.assertRaises(APIError):
                        owner.request('GET',path)
                with self.assertRaises(APIError):
                    c.request('GET',path)
                document=owner.request('GET',path)
                self.assertEqual(verify(document,'sample',secret),c.receipt('sample')['net_u'])
                with self.assertRaises(Problem):
                    verify(document,'sample',os.urandom(32))
            finally:
                server.shutdown()
                thread.join()
