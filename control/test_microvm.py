"""Run as an ordinary Ubuntu user with VANDER_CELL_ASSETS and delegated systemd scopes."""
import json, os, sys, tempfile, threading, time, unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .store import uid,Problem
from .__main__ import Server
from .policy import Limits
from .evidence import archive,history,verify,signature
from clients.vander import Client,APIError


def _controller():
    """Dedicated subprocess with its own SQLite file. No HTTP listener or inherited keys."""
    from .microvm import MicroVM
    db, owner, key, spec = json.loads(sys.stdin.readline())
    vm = MicroVM(db, owner, mode="firecracker-dev", assets=os.environ["VANDER_CELL_ASSETS"])
    try:
        token = vm.request("POST", "/v1/keys", owner, dict(
            task="demo-task", project="demo", ttl_s=600, scopes=["run", "read", "files", "stop"]), uid())[1]["token"]
        ticket = vm.request("POST", "/v1/sandboxes", token, spec, key)[1]
        until = time.monotonic()+20
        while time.monotonic() < until:
            op = vm.request("GET", "/v1/operations/"+ticket["id"], token)[1]
            if op["status"] == "succeeded":
                print(json.dumps([ticket,token]), flush=True)
                sys.stdin.readline()
                return
            if op["status"] != "pending":
                raise RuntimeError("guest did not boot")
            time.sleep(.05)
        raise TimeoutError("boot timeout")
    finally:
        vm.close()


@unittest.skipUnless(sys.platform=='linux' and os.getenv('VANDER_CELL_ASSETS'),'requires explicitly provisioned KVM fixture')
class Crash(unittest.TestCase):
    def test_sigkill(self):
        import select, signal, sqlite3, subprocess
        from contextlib import closing
        from .microvm import MicroVM, gone, HOLD
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder)/"kill.db"
            owner,key = uid(),uid()
            spec = dict(task="demo-task",template="summary-v1",budget_u=1000,ttl_s=45)
            with subprocess.Popen([sys.executable,"-B","-c","from control.test_microvm import _controller; _controller()"],
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as child:
                try:
                    print(json.dumps([str(db),owner,key,spec]),file=child.stdin,flush=True)
                    self.assertTrue(select.select([child.stdout],[],[],25)[0])
                    ticket,token = json.loads(child.stdout.readline())
                    with closing(sqlite3.connect(db)) as con:
                        boot,scope,epoch = con.execute("SELECT boot,scope,epoch FROM vm_sessions").fetchone()
                        self.assertTrue(scope)
                        self.assertFalse(gone(boot,scope))
                        self.assertGreater(con.execute("SELECT pids FROM vm_samples WHERE n=1").fetchone()[0],0)
                        self.assertEqual(con.execute("SELECT held FROM budgets WHERE id='task/demo-task'").fetchone()[0],HOLD)
                finally:
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=4)
                self.assertEqual(child.returncode,-signal.SIGKILL)
            receipt = Path(str(db)+".fences")/(epoch+".fenced")
            until = time.monotonic()+10
            while not receipt.exists() and time.monotonic()<until:
                time.sleep(.05)
            proof = receipt.read_bytes()
            self.assertTrue(gone(boot,scope))
            receipt.write_bytes(b"0"*64+b"\n")
            with closing(MicroVM(db,owner,mode="firecracker-dev",assets=os.environ["VANDER_CELL_ASSETS"])) as vm:
                vm.sweep()
                with vm.tx() as con:
                    self.assertEqual(con.execute("SELECT state FROM boxes").fetchone()["state"],"QUARANTINE")
                    self.assertEqual(con.execute("SELECT held FROM budgets WHERE id='task/demo-task'").fetchone()["held"],HOLD)
            receipt.write_bytes(proof)
            secret = os.urandom(32)
            for _ in range(2):
                with closing(MicroVM(db,owner,mode="firecracker-dev",assets=os.environ["VANDER_CELL_ASSETS"])) as vm:
                    self.assertEqual(vm.request("POST","/v1/sandboxes",token,spec,key)[1],ticket)
                    until=time.monotonic()+10
                    while not gone(boot,scope) and time.monotonic()<until:
                        time.sleep(.05)
                    self.assertTrue(gone(boot,scope))
                    vm.sweep()
                    vm.sweep()
                    self.assertEqual(vm.request("GET","/v1/sandboxes/"+ticket["resource"],token)[1]["state"],"TERMINATED")
                    with vm.tx() as con:
                        for sql,n in (("SELECT count(*) n FROM boxes",1),
                                      ("SELECT count(*) n FROM audit WHERE action='fenced-waiver'",1),
                                      ("SELECT count(*) n FROM audit WHERE action='boot'",1),
                                      ("SELECT count(*) n FROM journal WHERE debit!=0",0),
                                      ("SELECT count(*) n FROM budgets WHERE held!=0 OR spent!=0",0)):
                            self.assertEqual(con.execute(sql).fetchone()["n"],n)
                    self.assertEqual(archive(vm,"demo-task",secret)["net_u"],0)

@unittest.skipUnless(sys.platform=='linux' and os.getenv('VANDER_CELL_ASSETS'),'requires explicitly provisioned KVM fixture')
class Journey(unittest.TestCase):
    def setUp(self):
        from .microvm import MicroVM
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'cell'
        self.cfg=dict(mode='firecracker-dev',assets=os.environ['VANDER_CELL_ASSETS'],limits=Limits(2,3 if self._testMethodName in ('test_siblings','test_restore_loss') else 2))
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
            with self.assertRaisesRegex(Problem,'SCOPE_UNVERIFIED'), self.s.tx() as db:
                db.execute("UPDATE vm_sessions SET scope=NULL WHERE box=?",(box,))
                self.s.recover(db,self.s.getbox(db,box,'lab'))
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
            from unittest.mock import patch
            with patch("control.microvm.MAX_COMMANDS",1), self.assertRaises(APIError):
                c.start(box,['last-result'])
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
        from distribution.cell import export
        with self.s.tx() as db:
            day=db.execute("SELECT day FROM journal WHERE box=? AND debit>0",(box,)).fetchone()['day']
            self.s.refund(db,box,day,1,uid())
        corrected=archive(self.s,'lab',secret)
        self.assertEqual(corrected['net_u'],invoice['net_u']-1)
        dest=self.path.parent/'statement.jsonl'
        export(self.s,dest)
        rows={}
        for line in dest.read_text().splitlines():
            item=json.loads(line)
            rows.setdefault(item['table'],[]).append(item['row'])
        self.assertEqual(sum(x['amount'] for x in rows['credits']),1)
        self.assertEqual(sum(x['delta_hold'] for x in rows['movements']),0)
        self.assertEqual(sum(x['amount'] for x in rows['postings'] if x['account']=='usage'),corrected['net_u'])
        saved=next(x for x in rows['statements'] if x['version']==corrected['version'])
        signed=json.loads(saved['document'])
        self.assertEqual(sorted(rows['vm_samples'],key=lambda r:r['n']),signed['data']['meter'])
        self.assertEqual(verify(signed,'lab',secret),corrected['net_u'])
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

    def test_guest_tty(self):
        self.provision('screen')
        def session():
            key=self.owner.issue('screen','screen')
            return Client(key['token'],self.endpoint),key['id']
        c,_=session()
        other,key=session()
        self.assertTrue(c.system()['live_terminal'])
        with c.sandbox(task='screen',budget_u=1500,ttl_s=45,template='summary-v1') as box:
            def start(client, timeout=3):
                op=client.start(box,['pty-demo','live'],timeout)
                stream=client.events(op['id'])
                self.assertEqual(next(stream)['data'],'tty ready\n')
                stream.close()
                self.assertEqual(client.poll(op['id'])['status'],'pending')
                return op['id']
            oid=completed=start(c)
            with self.assertRaises(APIError):
                other.terminal(oid,input='quit')
            with self.assertRaises(APIError):
                c.pause(box)
            ack=c.terminal(oid,rows=34,cols=122,key='dimensions')
            self.assertEqual(c.terminal(oid,rows=34,cols=122,key='dimensions'),ack)
            for text in ('sum','count','quit'):
                c.terminal(oid,input=text)
            frames=list(c.events(oid,after=1))
            self.assertEqual([e['data'] for e in frames],['size 34x122\n','21\n','3\n','bye\n',''])
            self.assertEqual(frames[-1]['exit_code'],0)
            oid=start(c)
            c.cancel(oid)
            self.assertEqual(list(c.events(oid))[-1]['channel'],'cancelled')
            oid=start(c,1)
            self.assertEqual(list(c.events(oid))[-1]['exit_code'],124)
            oid=start(other)
            self.owner.revoke(key)
            with self.assertRaises(APIError):
                next(other.events(oid,after=1))
            with self.assertRaises(APIError):
                other.terminal(oid,input='sum')
            until=time.monotonic()+3
            while c.poll(oid)['status']=='pending' and time.monotonic()<until:
                time.sleep(.05)
            self.assertEqual(c.poll(oid)['status'],'failed')
            self.assertEqual(c.inspect(box)['state'],'READY')
            with self.s.tx() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM terminal_inputs').fetchone()[0],0)
        self.assertEqual(c.usage(box)['held_u'],0)
        with self.assertRaises(APIError) as gone:
            list(c.events(completed))
        self.assertEqual(gone.exception.status,410)
        self.assertEqual(c.poll(completed)['status'],'succeeded')
        archive(self.s,'screen',os.urandom(32))

    def test_restore_loss(self):
        from .microvm import Channel
        from unittest.mock import patch
        self.provision('lost')
        token=self.owner.issue('lost','lost',scopes=['run','read','files','stop','fork'])
        c=Client(token['token'],self.endpoint)
        spec=dict(task='lost',budget_u=900,ttl_s=45,template='summary-v1')
        actual=Channel.call
        restored=[]
        def interrupt(channel,action,data=None,timeout=15):
            result=actual(channel,action,data,timeout)
            if action=='boot' and data is not None:
                restored.append(result['pids'])
                raise OSError('lost restore acknowledgement')
            return result
        with c.sandbox(**spec) as parent:
            c.write(parent,'data.json','[31]')
            first=list(c.run(parent,['json-summary','data.json']))[0]['data']
            c.pause(parent)
            survivor=c.fork(parent,**spec)['resource']
            try:
                with patch.object(Channel,'call',interrupt):
                    op=c.mutate(parent,'fork',spec)
                    with self.assertRaisesRegex(RuntimeError,'VM_INTERRUPTED'):
                        c.wait(op)
                self.assertEqual(len(restored),1)
                self.assertGreater(restored[0],0)
                self.assertEqual(c.usage(op['resource'])['held_u'],0)
                self.assertEqual(c.request('GET','/balance')['held_u'],1200)
                self.assertEqual(list(c.run(survivor,['last-result']))[0]['data'],first)
                with self.s.tx() as db:
                    v=db.execute('SELECT * FROM vm_sessions WHERE box=?',(op['resource'],)).fetchone()
                    self.assertTrue(self.s.fenced(db,v))
                replacement=c.fork(parent,**spec)['resource']
                try:
                    self.assertEqual(list(c.run(replacement,['last-result']))[0]['data'],first)
                finally:
                    c.stop(replacement)
            finally:
                c.stop(survivor)
        self.assertEqual(c.request('GET','/balance')['held_u'],0)
        self.assertFalse(self.s.checkpoints)
        archive(self.s,'lost',os.urandom(32))

    def test_siblings(self):
        self.provision('pair')
        token=self.owner.issue('pair','pair',scopes=['run','read','files','stop','fork'])
        c=Client(token['token'],self.endpoint)
        opts=dict(task='pair',budget_u=900,ttl_s=45,template='summary-v1')
        def value(box,last=False):
            argv=['last-result'] if last else ['json-summary','data.json']
            return json.loads(list(c.run(box,argv))[0]['data'])
        with c.sandbox(**opts) as parent:
            c.write(parent,'data.json','[7]')
            base=value(parent)
            c.pause(parent)
            root=Path(self.s.checkpoints[parent]['root'])
            children=[]
            try:
                children.append(c.fork(parent,**opts)['resource'])
                with self.assertRaises(APIError):
                    c.fork(parent,**dict(opts,budget_u=599))
                children.append(c.fork(parent,**dict(opts,budget_u=1100))['resource'])
                with self.assertRaises(APIError):
                    c.fork(parent,**opts)
                with self.assertRaises(APIError):
                    c.resume(parent)
                c.pause(children[1])
                c.resume(children[1])
                self.assertEqual([value(b,True) for b in children],[base,base])
                def edit(item):
                    i,b=item
                    c.write(b,'data.json',json.dumps([i+20]))
                    return value(b)['sum']
                with ThreadPoolExecutor(2) as pool:
                    self.assertEqual(list(pool.map(edit,enumerate(children))),[20,21])
                self.assertEqual([value(b,True)['sum'] for b in children],[20,21])
                with self.s.tx() as db:
                    self.assertEqual([self.s.budget(db,'box/'+b)['cap'] for b in children],[900,1100])
                self.assertEqual(c.request('GET','/balance')['held_u'],1800)
                c.stop(children[0])
                children.pop(0)
                self.assertTrue(root.exists())
                c.resume(parent)
                self.assertEqual(value(parent,True),base)
                self.assertEqual(value(parent)['sum'],7)
                self.assertEqual(value(children[0])['sum'],21)
                self.assertFalse(any((root/name).exists() for name in ('state','memory')))
            finally:
                for b in children:
                    c.stop(b)
        self.assertFalse(self.s.checkpoints)
        self.assertEqual(c.request('GET','/balance')['held_u'],0)
        self.assertFalse(root.exists())
        self.assertEqual(len(c.receipt('pair')['attempts']),3)
        archive(self.s,'pair',os.urandom(32))

    def test_fork(self):
        c,_=self.provision('same')
        token=self.owner.issue('same','same',scopes=['run','read','files','stop','fork'])
        full=Client(token['token'],self.endpoint)
        spec=dict(task='same',budget_u=1200,ttl_s=45,template='summary-v1')
        def value(box,argv):
            return json.loads(list(full.run(box,argv))[0]['data'])
        def run(box):
            return value(box,['json-summary','data.json'])
        with full.sandbox(**spec) as parent:
            full.write(parent,'data.json','[9,2]')
            first=run(parent)
            with self.assertRaises(APIError):
                full.mutate(parent,'fork',spec)
            full.pause(parent)
            with self.assertRaises(APIError):
                c.mutate(parent,'fork',spec)
            key=uid()
            rev=full.inspect(parent)['revision']
            def submit(_):
                return full.mutate(parent,'fork',spec,key,rev)
            with ThreadPoolExecutor(3) as pool:
                tickets=list(pool.map(submit,range(3)))
            self.assertEqual(tickets,[tickets[0]]*3)
            child=tickets[0]['resource']
            self.assertNotEqual(child,parent)
            try:
                full.wait(tickets[0])
                self.assertEqual(full.inspect(parent)['state'],'PAUSED')
                self.assertEqual(value(child,['last-result']),first)
                self.assertEqual(run(child)['sequence'],2)
                full.write(child,'data.json','[80]')
                full.resume(parent)
                self.assertEqual(value(parent,['last-result']),first)
                with ThreadPoolExecutor(2) as pool:
                    a,b=pool.map(run,[parent,child])
                self.assertEqual((a['sum'],a['sequence'],b['sum'],b['sequence']),(11,2,80,3))
                self.assertEqual(full.usage(parent)['held_u']+full.usage(child)['held_u'],1200)
            finally:
                full.stop(child)
        receipt=full.receipt('same')
        self.assertEqual(len(receipt['attempts']),2)
        self.assertEqual(full.request('GET','/balance')['held_u'],0)
        self.assertEqual(archive(self.s,'same',os.urandom(32))['net_u'],receipt['net_u'])

    def test_idle(self):
        self.s.auto_wake=True
        self.s.idle=2
        c,_=self.provision('idle')
        with c.sandbox(task='idle',budget_u=2000) as box:
            c.write(box,'data.json','[8]')
            first=json.loads(list(c.run(box,['json-summary','data.json']))[0]['data'])
            until=time.monotonic()+9
            while c.inspect(box)['state']!='PAUSED' and time.monotonic()<until:
                time.sleep(.15)
            self.assertEqual(c.inspect(box)['state'],'PAUSED')
            self.assertEqual(c.samples(box)['items'][-1]['pids'],0)
            time.sleep(.6)
            self.assertGreater(c.usage(box)['stored_mib_us'],0)
            last=json.loads(list(c.run(box,['last-result']))[0]['data'])
            self.assertEqual(last,first)
            self.assertEqual(c.inspect(box)['state'],'READY')
            c.pause(box)
            with self.assertRaises(APIError):
                c.start(box,['last-result'])
        self.assertEqual(c.usage(box)['held_u'],0)

    def test_sleep_refusal(self):
        from unittest.mock import patch
        from .microvm import Channel
        c,_=self.provision('disk')
        actual=Channel.call
        def low_space(channel,action,data=None,timeout=15):
            if action=='pause':
                return dict(actual(channel,'sample'),refusal='SNAPSHOT_SPACE')
            return actual(channel,action,data,timeout)
        with c.sandbox(task='disk',budget_u=2000) as box:
            c.write(box,'data.json','[9]')
            first=json.loads(list(c.run(box,['json-summary','data.json']))[0]['data'])
            with patch.object(Channel,'call',low_space), self.assertRaisesRegex(RuntimeError,'SNAPSHOT_SPACE'):
                c.pause(box)
            self.assertEqual(c.inspect(box)['state'],'READY')
            self.assertEqual(c.usage(box)['held_u'],600)
            self.assertEqual(json.loads(list(c.run(box,['last-result']))[0]['data']),first)
            c.pause(box)
            root=Path(self.s.checkpoints[box]['root'])
            self.assertTrue((root/'memory').is_file())
            c.resume(box)
            self.assertFalse((root/'memory').exists())
            self.assertEqual(json.loads(list(c.run(box,['last-result']))[0]['data']),first)
        self.assertFalse(root.exists())

    def test_orphan_branch(self):
        c,_=self.provision('orphan')
        full=Client(self.owner.issue('orphan','orphan',scopes=['run','read','files','stop','fork'])['token'],self.endpoint)
        opts=dict(task='orphan',budget_u=1200,ttl_s=45,template='summary-v1')
        with full.sandbox(**opts) as parent:
            c.write(parent,'data.json','[83]')
            first=json.loads(list(c.run(parent,['json-summary','data.json']))[0]['data'])
            c.pause(parent)
            root=Path(self.s.checkpoints[parent]['root'])
            child=full.fork(parent,**opts)['resource']
        try:
            self.assertFalse(root.exists())
            self.assertEqual(c.usage(parent)['held_u'],0)
            self.assertEqual(c.usage(child)['held_u'],600)
            self.assertEqual(json.loads(list(c.run(child,['last-result']))[0]['data']),first)
            c.write(child,'data.json','[24]')
            self.assertEqual(json.loads(list(c.run(child,['json-summary','data.json']))[0]['data'])['sum'],24)
        finally:
            c.stop(child)
        self.assertEqual(c.request('GET','/balance')['held_u'],0)
        self.assertFalse(self.s.checkpoints)
