import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .store import Problem,uid,day,DEFAULT
from .service import Service

class Commands(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now=1800000000
        self.path=os.environ.get('VANDER_TEST_DB',str(Path(folder.name)/'cell.db'))
        self.owner=uid()
        self.s=Service(self.path,self.owner,clock=lambda:self.now)
        self.project=uid()
        self.task=uid()
        with self.s.tx() as db:
            self.s.seed(db,self.task,self.project,uid(),uid(),500 if self._testMethodName=='test_pause_fork' else 250)
        self.issue=dict(task=self.task,project=self.project,ttl_s=1800,scopes=['read','run','files','fork','stop'])
        self.key=self.s.request('POST','/v1/keys',self.owner,self.issue,self.task)[1]
        self.spec=dict(task=self.task,template='python-v1',ttl_s=600,budget_u=200)

    def call(self,path='',data=None,key=None,method='POST',revision=1):
        return self.s.request(method,'/v1/sandboxes'+path,self.key['token'],data,key or uid(),f'"{revision}"')[1]

    def get(self,path):
        return self.s.request('GET','/v1/'+path,self.key['token'])[1]

    def test_contention(self):
        def create(n):
            try:
                return self.call(data=dict(self.spec,budget_u=200+40*(n%2)))['resource']
            except Problem as error:
                self.assertEqual(error.body['code'],'BUDGET')
        with ThreadPoolExecutor(8) as pool:
            accepted=list(filter(bool,pool.map(create,range(32))))
        self.assertEqual(len(accepted),1)
        self.assertEqual(self.get('balance')['held_u'],140)
        self.assertEqual(len(self.get('sandboxes')['items']),1)

    def test_replay(self):
        with ThreadPoolExecutor(6) as pool:
            results=list(pool.map(lambda _:self.call(data=self.spec,key='repeat'),range(12)))
        self.assertTrue(all(x==results[0] for x in results))
        with self.assertRaisesRegex(Problem,'CONFLICT'):
            self.call(data=dict(self.spec,budget_u=240),key='repeat')
        self.now+=590
        self.call(data=self.spec,key='repeat')
        self.now+=10
        self.assertEqual(self.get('sandboxes')['items'][0]['state'],'TERMINATED')
        self.assertEqual(self.get('balance')['held_u'],0)

    def test_rollback(self):
        old=self.s.audit
        def crash(*args):
            raise RuntimeError()
        self.s.audit=crash
        with self.assertRaises(RuntimeError):
            self.call(data=self.spec,key='repeat')
        self.s.audit=old
        self.assertFalse(self.get('sandboxes')['items'])
        self.assertEqual(self.get('balance')['held_u'],0)
        self.call(data=self.spec,key='repeat')

    def test_auth(self):
        with self.assertRaisesRegex(Problem,'KEY_ALREADY'):
            self.s.request('POST','/v1/keys',self.owner,self.issue,self.task)
        with self.assertRaisesRegex(Problem,'NOT_FOUND'):
            self.call(data=dict(self.spec,task='demo-task'))
        self.s.request('DELETE','/v1/keys/'+self.key['id'],self.owner,key='delete-'+self.task)
        with self.assertRaisesRegex(Problem,'AUTH'):
            self.get('balance')

    def test_commands(self):
        bid=self.call(data=self.spec)['resource']
        path='/'+bid
        with self.assertRaisesRegex(Problem,'PATH'):
            self.call(path+'/files',dict(path='../file',text='bad'),method='PUT')
        with self.assertRaisesRegex(Problem,'UNSUPPORTED'):
            self.call(path+'/commands',dict(argv=['unsupported'],timeout_s=1))
        for i in range(5):
            self.call(path+'/commands',dict(argv=['echo','hello'],timeout_s=1))
        self.assertEqual(self.get('balance')['spent_u'],61)
        self.assertEqual(self.get('sandboxes'+path)['state'],'PAUSED')
        self.call(path,method='DELETE')
        from .operator import limit
        first=self.get('tasks/'+self.task+'/receipt')
        for scope in ('task/'+self.task,'box/'+bid):
            with self.assertRaisesRegex(Problem,'IMMUTABLE_CAP'):
                limit(self.s,scope,220)
        from .evidence import archive,history
        secret=uid().encode()
        original=archive(self.s,self.task,secret)
        self.assertEqual(original['net_u'],61)
        self.assertEqual(original,archive(self.s,self.task,secret))
        changed=self.get('tasks/'+self.task+'/receipt')
        self.assertEqual(changed,first)
        with self.s.tx() as db:
            for _ in range(2):
                self.s.refund(db,bid,day(self.now),20,'credit-'+bid)
        receipt=self.get('tasks/'+self.task+'/receipt')
        self.assertEqual(receipt['receipt_version'],changed['receipt_version']+1)
        self.assertEqual(receipt['net_u'],41)
        with self.s.tx() as db:
            entries=db.execute('SELECT original,amount FROM credits WHERE reversal=?',('refund/credit-'+bid,)).fetchall()
            self.assertEqual(len(entries),2)
            self.assertEqual(sum(x['amount'] for x in entries),20)
            org=db.execute('SELECT org FROM tasks WHERE id=?',(self.task,)).fetchone()['org']
            self.assertEqual(self.s.budget(db,'wallet/'+org)['spent'],41)
            self.assertEqual(self.s.budget(db,'period/'+org+'/'+day(self.now))['spent'],61)
            with self.assertRaisesRegex(Problem,'EXCESS_REFUND'):
                self.s.refund(db,bid,day(self.now),14,uid(),entries[0]['original'])
        correction=archive(self.s,self.task,secret)
        self.assertEqual(correction['credits_u'],20)
        self.assertFalse(correction['collectible'])
        self.assertEqual(history(self.s,self.task,original['version'],secret)['data']['receipt'],first)
        with self.assertRaisesRegex(Problem,'SIGNATURE'):
            history(self.s,self.task,correction['version'],uid().encode())
        with self.s.tx() as db:
            sums=db.execute("SELECT account,sum(amount) n FROM postings WHERE box=? GROUP BY account",(bid,)).fetchall()
            self.assertEqual({x['account']:int(x['n']) for x in sums},{'prepaid':-41,'usage':41})
        self.assertEqual(self.get('balance')['spent_u'],61)

    def test_pause_fork(self):
        parent='/'+self.call(data=self.spec)['resource']
        self.call(parent+'/files',dict(path='hello',text='parent'),method='PUT')
        child='/'+self.call(parent+'/fork',self.spec)['resource']
        self.call(child+'/files',dict(path='hello',text='child'),method='PUT')
        self.call(parent+'/pause')
        with self.assertRaisesRegex(Problem,'REVISION'):
            self.call(parent+'/resume')
        self.call(parent+'/resume',revision=2)
        data=self.s.request('GET','/v1/sandboxes'+parent+'/files',self.key['token'],query={'path':'hello'})[1]
        self.assertEqual(data['text'],'parent')

    def test_scope_boundaries(self):
        bid=self.call(data=self.spec)['resource']
        cmd='/'+bid+'/commands'
        op=self.call(cmd,dict(argv=['echo','payload'],timeout_s=1))
        def issue(task,project,scopes):
            return self.s.request('POST','/v1/keys',self.owner,
                dict(self.issue,task=task,project=project,scopes=scopes),uid())[1]['token']
        weak=issue(self.task,self.project,['read','run'])
        with self.assertRaisesRegex(Problem,'SCOPE'):
            self.s.request('GET','/v1/operations/'+op['id']+'/events',weak)
        with self.assertRaisesRegex(Problem,'SCOPE'):
            self.s.request('POST','/v1/sandboxes'+cmd,weak,dict(argv=['cat','x'],timeout_s=1),uid(),'"1"')
        other=issue('demo-task','demo',self.issue['scopes'])
        for path in ('sandboxes/'+bid,'operations/'+op['id']+'/events','tasks/'+self.task+'/receipt'):
            with self.assertRaisesRegex(Problem,'NOT_FOUND'):
                self.s.request('GET','/v1/'+path,other)
        self.now+=1800
        with self.assertRaisesRegex(Problem,'AUTH'):
            self.get('balance')

    def test_rotate(self):
        route='/v1/keys/'+self.key['id']+'/rotate'
        secret=self.s.request('POST',route,self.owner,key='rotate-'+self.task)[1]
        with self.assertRaisesRegex(Problem,'AUTH'):
            self.get('balance')
        with self.assertRaisesRegex(Problem,'KEY_ALREADY_ISSUED'):
            self.s.request('POST',route,self.owner,key='rotate-'+self.task)
        self.key=secret
        self.assertEqual(self.get('system')['task'],self.task)
        self.now+=1800
        with self.assertRaisesRegex(Problem,'AUTH'):
            self.get('balance')

    def test_idle_wake(self):
        self.s.auto_wake=True
        bid=self.call(data=self.spec)['resource']
        self.now+=151
        self.assertEqual(self.get('sandboxes/'+bid)['state'],'PAUSED')
        self.assertEqual(self.get('balance')['held_u'],0)
        self.call('/'+bid+'/commands',dict(argv=['pwd'],timeout_s=1),revision=2)
        self.assertEqual(self.get('sandboxes/'+bid)['state'],'READY')
        self.call('/'+bid+'/pause',revision=3)
        with self.assertRaisesRegex(Problem,'STATE'):
            self.call('/'+bid+'/commands',dict(argv=['pwd'],timeout_s=1),revision=4)

    def test_price(self):
        with self.assertRaisesRegex(Problem,'TARIFF'):
            Service(self.path,self.owner,prices=dict(DEFAULT,tariff='other'))
        with self.assertRaises(Problem):
            self.call(data=dict(self.spec,budget_u=139))
        self.assertEqual(self.s.hold,140)

    def test_account_history(self):
        from .operator import compact
        bid=self.call(data=self.spec)['resource']
        self.assertEqual(compact(self.s)['requests'],0)
        self.now+=610
        self.s.sweep()
        with self.s.tx() as db:
            values=db.execute('SELECT delta_hold FROM movements WHERE box=? ORDER BY seq',(bid,)).fetchall()
            self.assertEqual([v['delta_hold'] for v in values],[140,-140])
            db.execute('UPDATE credentials SET revoked=1 WHERE task=?',(self.task,))
        self.assertGreaterEqual(compact(self.s)['requests'],1)
        with self.assertRaisesRegex(Problem,'AUTH'):
            self.get('balance')

    def test_each_ancestor(self):
        with self.s.tx() as db:
            row=db.execute('SELECT * FROM tasks WHERE id=?',(self.task,)).fetchone()
            org=row['org']
            period=day(self.now)
            for date in [period,period[:7]]:
                db.execute('INSERT INTO budgets(id,cap) VALUES(?,250)',('period/'+org+'/'+date,))
        for target in ('task/'+self.task,'project/'+self.project,'agent/'+row['agent'],
                       'org/'+org,'wallet/'+org,'period/'+org+'/'+period,'period/'+org+'/'+period[:7]):
            with self.subTest(target=target):
                with self.s.tx() as db:
                    db.execute('UPDATE budgets SET cap=139 WHERE id=?',(target,))
                with self.assertRaisesRegex(Problem,'BUDGET'):
                    self.call(data=self.spec)
                with self.s.tx() as db:
                    self.assertFalse(db.execute('SELECT 1 FROM boxes WHERE task=?',(self.task,)).fetchone())
                    db.execute('UPDATE budgets SET cap=250 WHERE id=?',(target,))
        bid=self.call(data=dict(self.spec,budget_u=140))['resource']
        self.call('/'+bid+'/commands',dict(argv=['pwd'],timeout_s=1))
        self.assertEqual(self.get('sandboxes/'+bid)['state'],'PAUSED')
        self.assertEqual(self.get('balance')['held_u'],0)
