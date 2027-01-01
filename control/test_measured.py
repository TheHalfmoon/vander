"""Linux integration tests. Dedicated database only, no inherited customer settings."""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from clients.vander import Client,APIError
from .__main__ import Server
from .service import Service
from .store import uid,Problem,DEFAULT
from .operator import provision
from . import jobs

PRICE=dict(DEFAULT,tariff='development-2027',cpu_u_per_hour=500000,ram_u_per_gib_hour=200000)

class Measured(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=os.environ.get('VANDER_MEASURE_DB',str(Path(tmp.name)/'db'))
        from .reuse import SerialPostgres
        reuse=os.environ.get('VANDER_REUSE_TEST')=='1'
        from .pool import PooledPostgres
        pooled=os.environ.get('VANDER_POOL_TEST')=='1'
        self.s=(PooledPostgres if pooled else SerialPostgres if reuse else Service)(self.path,uid(),prices=PRICE,mode='linux-dev',
                       bootstrap='VANDER_MEASURE_DB' not in os.environ)
        if reuse or pooled:
            self.addCleanup(self.s.close)
        self.task,self.project=uid(),uid()
        provision(self.s,self.task,self.project,uid(),uid(),30000)
        self.server=Server(self.s)
        self.addCleanup(self.server.server_close)
        self.url='http://127.0.0.1:'+str(self.server.server_port)
        self.owner=Client(self.s.owner,self.url)

    def start(self):
        t=threading.Thread(target=self.server.serve_forever)
        t.start()
        self.addCleanup(t.join)
        self.addCleanup(self.server.shutdown)
        self.key=self.owner.issue(self.project,self.task)
        return Client(self.key['token'],self.url)

    def test_journey(self):
        c=self.start()
        self.assertEqual(c.request('GET','/alerts')['items'],[])
        self.assertEqual(c.request('GET','/system')['mode'],'linux-dev')
        with c.sandbox(task=self.task,budget_u=20000) as box:
            c.write(box,'data.json','[10,20,30]')
            c.write(box,'hello.py',"print('ok')")
            self.assertEqual(list(c.run(box,['python','hello.py']))[0]['data'],'ok\n')
            self.assertIn('"sum":60',list(c.run(box,['json-summary','data.json']))[0]['data'])
            frames=list(c.run(box,['stream-demo']))
            self.assertEqual([f['channel'] for f in frames],['stdout','stderr','stdout','exit'])
            c.pause(box)
            c.resume(box)
            self.assertEqual(c.read(box,'data.json'),'[10,20,30]')
            self.assertEqual(list(c.run(box,['wait'],1))[-1]['exit_code'],124)
            samples=c.request('GET','/sandboxes/'+box+'/samples')['items']
            self.assertEqual(len(samples),4)
            self.assertTrue(all(x['stored_bytes']==21 for x in samples))
        from .evidence import export,verify
        key=uid().encode()
        bill=c.receipt(self.task)
        proof=export(self.s,self.task,key)
        self.assertEqual(verify(proof,self.task,key),bill['net_u'])
        proof['data']['receipt']['net_u']+=1
        with self.assertRaisesRegex(Problem,'SIGNATURE'):
            verify(proof,self.task,key)
        total=sum(x['cpu_us']*1024*PRICE['cpu_u_per_hour']+
                  ((x['peak_kib']+1023)//1024)*x['wall_us']*PRICE['ram_u_per_gib_hour'] for x in samples)
        self.assertEqual(bill['net_u'],total//(3600000000*1024))
        self.assertGreater(bill['net_u'],0)
        self.assertLessEqual(bill['net_u'],20000)
        self.assertEqual(c.request('GET','/balance')['held_u'],0)
        self.assertEqual(c.request('GET','/sandboxes/'+box+'/tree')['files'],[])

    def test_cancel_and_deny(self):
        c=self.start()
        with c.sandbox(task=self.task,budget_u=20000) as box:
            op=c.mutate(box,'commands',dict(argv=['wait'],timeout_s=3))
            time.sleep(.25)
            key=uid()
            response=c.cancel(op['id'],key=key)
            self.assertEqual(response,c.cancel(op['id'],key=key))
            self.assertIn(response['status'],('pending','failed'))
            with self.assertRaises(RuntimeError):
                c.wait(response)
            self.assertEqual(c.poll(op['id'])['status'],'failed')
            failed=c.mutate(box,'commands',dict(argv=['unsupported'],timeout_s=1))
            with self.assertRaises(RuntimeError):
                c.wait(failed)
            self.assertEqual(c.usage(box)['spent_u'],0)
        self.owner.revoke(self.key['id'])
        with self.assertRaises(APIError):
            c.request('GET','/system')

    def test_alert_and_queue_bound(self):
        s=self.s
        tok=s.request('POST','/v1/keys',s.owner,dict(task=self.task,project=self.project,
            ttl_s=600,scopes=['read','files','run','stop']),uid())[1]['token']
        def create():
            return s.request('POST','/v1/sandboxes',tok,dict(task=self.task,ttl_s=600,
                budget_u=30000,template='python-v1'),uid())[1]['resource']
        bids=[create() for _ in range(3)]
        def queue(bid):
            return s.request('POST','/v1/sandboxes/'+bid+'/commands',tok,
                dict(argv=['pwd'],timeout_s=1),uid(),'"1"')
        queue(bids[0])
        queue(bids[1])
        with self.assertRaisesRegex(Problem,'QUEUE_FULL'):
            queue(bids[2])
        for bid in bids[:2]:
            s.request('DELETE','/v1/sandboxes/'+bid,tok,key=uid())
        bid=bids[2]
        with s.tx() as db:
            for _ in range(9):
                b=s.getbox(db,bid,self.task)
                s.settle(db,b,uid(),b['hold_day'],20000000,0,'alert-fixture')
                s.renew(db,bid,int(s.clock()))
        self.assertEqual([x['action'] for x in s.request('GET','/v1/alerts',tok)[1]['items']],['budget-80'])
        s.request('DELETE','/v1/sandboxes/'+bid,tok,key=uid())

    def test_fence_before_release(self):
        from unittest.mock import patch
        entered,release=threading.Event(),threading.Event()
        c=self.start()
        box=c.create(self.task,20000)['resource']
        def delayed(*args,cancelled):
            entered.set()
            release.wait(5)
            if cancelled():
                raise RuntimeError('stopped')
            raise AssertionError('unfenced')
        with patch('runner.worker.run',side_effect=delayed):
            op=c.mutate(box,'commands',dict(argv=['wait'],timeout_s=3))
            self.assertTrue(entered.wait(4))
            try:
                stop=c.request('DELETE','/sandboxes/'+box)
                self.assertEqual(stop['status'],'pending')
                self.assertEqual(c.inspect(box)['state'],'STOPPING')
                self.assertEqual(c.usage(box)['held_u'],self.s.hold)
                self.assertEqual(c.poll(op['id'])['status'],'pending')
            finally:
                release.set()
            c.wait(stop)
            self.assertEqual(c.inspect(box)['state'],'TERMINATED')
            self.assertEqual(c.usage(box)['held_u'],0)
            self.assertEqual(c.poll(op['id'])['status'],'failed')

    def test_checkpoint_execution(self):
        from snapshots.client import seal,restore
        from snapshots.store import Store
        c=self.start()
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'checkpoints')
            try:
                with c.sandbox(task=self.task,budget_u=10000) as box:
                    c.write(box,'data.json','[7,11]')
                    with self.assertRaises(ValueError):
                        seal(c,store,box)
                    c.pause(box)
                    saved=seal(c,store,box)
                with restore(c,store,saved,10000,uid()) as first:
                    self.assertIn('"sum":18',list(c.run(first,['json-summary','data.json']))[0]['data'])
                    c.write(first,'data.json','[]')
                with restore(c,store,saved,10000,uid()) as second:
                    self.assertEqual(c.read(second,'data.json'),'[7,11]')
                self.assertEqual(c.request('GET','/balance')['held_u'],0)
            finally:
                store.close()

    def test_restart(self):
        s=self.s
        tok=s.request('POST','/v1/keys',s.owner,dict(task=self.task,project=self.project,
            ttl_s=600,scopes=['read','files','run','stop']),uid())[1]['token']
        bid=s.request('POST','/v1/sandboxes',tok,dict(task=self.task,ttl_s=600,
            budget_u=20000,template='python-v1'),uid())[1]['resource']
        path='/v1/sandboxes/'+bid
        data=dict(argv=['pwd'],timeout_s=1)
        op=s.request('POST',path+'/commands',tok,data,'restart','"1"')[1]
        self.assertEqual(op,s.request('POST',path+'/commands',tok,data,'restart','"1"')[1])
        args=jobs.claim(s)
        self.assertEqual(args[0],op['id'])
        with self.assertRaisesRegex(Problem,'BACKEND_MISMATCH'):
            Service(self.path,s.owner,prices=PRICE,bootstrap=False)
        reopened=Service(self.path,s.owner,prices=PRICE,mode='linux-dev',
                         clock=lambda:time.time()+15,bootstrap=False)
        reopened.sweep()
        self.assertIsNone(jobs.claim(reopened))
        self.assertEqual(reopened.request('GET','/v1/operations/'+op['id'],tok)[1]['error'],'LEASE_EXPIRED')
        reopened.request('DELETE',path,tok,key=uid())
        self.assertEqual(reopened.request('GET','/v1/balance',tok)[1]['held_u'],0)
