"""Run as an ordinary Ubuntu user with VANDER_CELL_ASSETS and delegated systemd scopes."""
import json, os, sys, tempfile, threading, time, unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .store import uid,Problem
from .__main__ import Server
from .policy import Limits
from .evidence import archive,history,verify,signature
from clients.vander import Client,APIError

@unittest.skipUnless(sys.platform=='linux' and os.getenv('VANDER_CELL_ASSETS'),'requires explicitly provisioned KVM fixture')
class Journey(unittest.TestCase):
    def setUp(self):
        from .microvm import MicroVM
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'cell'
        self.cfg=dict(mode='firecracker-dev',assets=os.environ['VANDER_CELL_ASSETS'],limits=Limits(2,2))
        self.s=MicroVM(self.path,uid(),**self.cfg)
        self.addCleanup(self.s.close)
        server=Server(self.s)
        self.addCleanup(server.server_close)
        thread=threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.endpoint='http://127.0.0.1:'+str(server.server_port)
        self.owner=Client(self.s.owner,self.endpoint)

    def provision(self,name):
        for path,body in [('organizations',dict(org=name)),('projects',dict(org=name,project=name)),
                          ('tasks',dict(org=name,project=name,agent=name,task=name))]:
            self.owner.request('POST','/'+path,body=dict(body,cap_u=3000),key=uid())
        token=self.owner.issue(name,name)
        return Client(token['token'],self.endpoint),token['id']

    def test_guest(self):
        from .microvm import MicroVM
        with self.assertRaises(BlockingIOError):
            MicroVM(self.path,self.s.owner,**self.cfg)
        c,k=self.provision('lab')
        foreign,_=self.provision('other')
        key=uid()
        with self.assertRaises(APIError):
            c.create('lab',599)
        with ThreadPoolExecutor(3) as pool:
            requests=list(pool.map(lambda _:c.create('lab',3000,key=key),range(3)))
        self.assertEqual([requests[0]]*3,requests)
        box=requests[0]['resource']
        try:
            c.wait(requests[0])
            self.assertEqual(c.usage(box)['held_u'],600)
            with self.assertRaises(APIError):
                foreign.inspect(box)
            with self.assertRaises(APIError):
                c.start(box,['sh'])
            c.write(box,'data.json','[true]')
            with self.assertRaises(APIError):
                c.start(box,['json-summary','data.json'])
            c.write(box,'data.json','[11,23,-4]')
            first=json.loads(list(c.run(box,['json-summary','data.json']))[0]['data'])
            self.assertEqual((first['sum'],first['sequence']),(30,1))
            c.pause(box)
            checkpoint=c.samples(box)['items'][-1]
            self.assertEqual(checkpoint['pids'],0)
            self.assertGreater(checkpoint['stored_bytes'],256*1024**2)
            c.resume(box)
            c.write(box,'data.json','[42]')
            self.assertEqual(json.loads(list(c.run(box,['last-result']))[0]['data']),first)
        finally:
            c.stop(box)
        self.assertEqual(c.create('lab',3000,key=key),requests[0])
        self.assertEqual(c.inspect(box)['state'],'TERMINATED')
        self.assertEqual(c.usage(box)['held_u'],0)
        self.assertGreater(c.usage(box)['stored_mib_us'],0)
        receipt=c.receipt('lab')
        secret=os.urandom(32)
        invoice=archive(self.s,'lab',secret)
        self.assertEqual(receipt['net_u'],invoice['net_u'])
        self.assertLessEqual(invoice['net_u'],600)
        self.assertGreater(invoice['net_u'],0)
        proof=history(self.s,'lab',invoice['version'],secret)
        proof['data']['meter'][-1]['cpu']+=1
        proof['mac']=signature(secret,proof['data'])
        with self.assertRaises(Problem):
            verify(proof,'lab',secret)
        self.owner.revoke(k)
        with self.assertRaises(APIError):
            c.inspect(box)

    def test_parallel(self):
        def run(n):
            name='team'+str(n)
            c,_=self.provision(name)
            with c.sandbox(task=name,budget_u=3000) as box:
                c.write(box,'data.json',json.dumps([n]))
                sync.wait(timeout=15)
                self.assertEqual(json.loads(list(c.run(box,['json-summary','data.json']))[0]['data'])['sum'],n)
            self.assertEqual(c.request('GET','/balance')['held_u'],0)
        sync=threading.Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(run,[1,2]))
