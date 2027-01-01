"""Offline reference checks. Run with python -B tests.py."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from model import I, H, charge, ceil, example, jobs, box, scenarios

class Guard:
    """One simulated budget, one closed epoch per authorization, amounts in u."""
    def __init__(self, cap):
        self.lock, self.cap = Lock(), cap
        self.requests, self.holds, self.events, self.final = {}, {}, {}, {}
        self.lost = 0

    def grant(self, key, amount, online=True):
        with self.lock:
            if amount <= 0:
                raise ValueError
            if key in self.requests:
                if self.requests[key] != amount:
                    raise ValueError
                return 'replay'
            if not online or sum(self.final.values())+sum(self.holds.values())+amount>self.cap:
                return 'deny'
            self.requests[key] = self.holds[key] = amount
            self.events[key] = {}
            return 'grant'

    def event(self, key, seq, cumulative, mono):
        with self.lock:
            if key not in self.holds:
                return 'late'
            if seq<1 or cumulative<0 or mono<0:
                raise ValueError
            seen = self.events[key]
            if seq in seen and seen[seq] != (cumulative,mono):
                raise ValueError
            seen[seq]=(cumulative,mono)
            return 'recorded'

    def close(self,key,last):
        with self.lock:
            if key in self.final:
                return self.final[key]
            stream = self.events[key]
            if not last or sorted(stream)!=list(range(1,last+1)):
                return None
            if any(stream[j][0]<stream[j-1][0] or stream[j][1]<=stream[j-1][1]
                   for j in range(2,last+1)):
                raise ValueError
            cost=stream[last][0]
            self.final[key]=min(cost,self.holds.pop(key))
            self.lost+=cost-self.final[key]
            return self.final[key]

    def abandon_after_fence(self,key):
        with self.lock:
            self.holds.pop(key)
            self.final[key]=0

class Tests(unittest.TestCase):
    def test_cost(self):
        self.assertEqual(charge(4*H,32*1024*H),356000)
        self.assertEqual(example(),{'Vander':356000,'E2B':1324800,'Northflank':533360,
          'Daytona SMT':926400,'Daytona two cores':1491200,'Vercel':1190400,'Blaxel':1324800,'Sprites 4GB':854000})
        self.assertEqual(jobs(),394024)
        self.assertGreater(jobs(100),example()['E2B']//2)

    def test_states(self):
        self.assertEqual(charge(0,4096*H),32000)
        self.assertEqual(charge(0,0,4096*H),600)
        self.assertEqual(charge(0,0),0)
        self.assertEqual(charge(1,0)*H,25000)
        part=charge(1800000,7372800000)
        self.assertEqual(2*int(part),56)
        self.assertEqual(int(part+part),57)
        for bad in [-1,1.5,True]:
            with self.assertRaises(ValueError):
                charge(bad,0)

    def test_capacity(self):
        a=scenarios()
        self.assertEqual((a[0]['slots'],a[0]['stranded_mib'],a[0]['sales_u']),(16,65536,957760000))
        self.assertEqual(a[3]['net_u'],-39702450)
        self.assertEqual(a[10]['slots'],26)
        self.assertEqual(a[6]['sales_u'],0)
        with self.assertRaises(ValueError):
            box(['burst',1,0,2,4,100,100,100,2,'threads'])
        physical=I['scenarios'][-1]
        self.assertEqual(box(['renamed',*physical[1:]])['net_u'],-276193250)
        with self.assertRaises(ValueError):
            box([*physical[:-1],'unknown'])
        self.assertEqual(charge(H//4,2048*H),22250)
        self.assertEqual(example()['E2B']//16,82800)

    def test_window(self):
        # 5 s + 1 s stop allowance + two 100 ms CPU quota periods
        self.assertEqual(ceil(charge(12400000,4096*6000000)),140)
        self.assertEqual(ceil(charge(12400000,4096*6000000,4096*6000000)),141)

    def test_race(self):
        g=Guard(100)
        with ThreadPoolExecutor(12) as pool:
            results=list(pool.map(lambda j:g.grant(j,10),range(64)))
        self.assertEqual(results.count('grant'),10)
        for k in list(g.holds):
            self.assertEqual(g.grant(k,10),'replay')
            with self.assertRaises(ValueError):
                g.grant(k,11)
            g.event(k,1,13,1)
            self.assertEqual(g.close(k,1),g.close(k,1))
        self.assertEqual((sum(g.final.values()),g.lost),(100,30))

    def test_reorder(self):
        g=Guard(9)
        g.grant('a',9)
        g.event('a',2,6,4)
        self.assertIsNone(g.close('a',2))
        self.assertEqual(g.grant('b',4),'deny')
        g.event('a',1,3,2)
        g.event('a',1,3,2)
        with self.assertRaises(ValueError):
            g.event('a',1,9,2)
        self.assertEqual(g.close('a',2),6)
        self.assertEqual(g.grant('b',3),'grant')

    def test_crash_and_delay(self):
        g=Guard(9)
        self.assertEqual(g.grant('a',9,False),'deny')
        g.grant('a',9)
        g.event('a',1,3,1)
        self.assertIsNone(g.close('a',2))
        g.abandon_after_fence('a')
        self.assertEqual(g.grant('b',9),'grant')
        self.assertEqual(g.event('a',2,9,4),'late')
        self.assertEqual(g.final['a'],0)

    def test_clock(self):
        g=Guard(10)
        g.grant('x',10)
        g.event('x',1,2,100)
        g.event('x',2,3,99)
        with self.assertRaises(ValueError):
            g.close('x',2)
        self.assertEqual(g.holds['x'],10)

if __name__=='__main__':
    unittest.main(verbosity=2)
