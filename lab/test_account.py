import concurrent.futures
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from .account import reserve, settle


class ShadowInvoice(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "trial.db"
        self.run_id = "ab"*16
        rows = [dict(at_ns=i*400_000_000, cpu_us=i*200000,
                     memory_bytes=0 if i in (0,2,5) else 1024, peak_bytes=2048,
                     pids=int(i not in (0,2,5)), phase="cold" if i<3 else "restored")
                for i in range(6)]
        self.report = dict(run_id=self.run_id, samples=rows, cold=dict(reaped=True,cpu_us=400000),
                           restored=dict(reaped=True,cpu_us=600000), final=dict(pids_current=0,cpu_stat=dict(usage_usec=1000000)),
                           files_removed=True, snapshot_bytes=268435456, snapshot_us=1000,
                           allocated_bytes=1048577, snapshot_retained_us=1000000)

    def test_replay_after_reopen(self):
        hold = reserve(self.path, self.run_id)
        self.assertEqual(hold["held_u"],140)
        invoice = settle(self.path,self.report)
        self.assertEqual(invoice["status"],"settled")
        self.assertEqual(invoice["spent_u"],7)
        self.assertEqual(invoice["released_u"],133)
        self.assertEqual(invoice["cpu_us"],1000000)
        self.assertEqual(invoice["ram_mib_us"],307200000)
        self.assertEqual(invoice["stored_mib_us"],2000000)
        self.assertEqual(invoice,settle(self.path,json.loads(json.dumps(self.report,sort_keys=True))))
        with self.assertRaisesRegex(ValueError,"conflicting replay"):
            settle(self.path,dict(self.report,snapshot_us=1001))
        with self.assertRaisesRegex(ValueError,"already reserved"):
            reserve(self.path,self.run_id)

    def test_fence_before_release(self):
        with self.assertRaisesRegex(ValueError,"unreserved"):
            settle(self.path,self.report)
        reserve(self.path,self.run_id)
        for change in [dict(cold={}),dict(restored=dict(reaped=1)),
                       dict(final=dict(pids_current=1)),dict(files_removed=False),
                       dict(final=dict(pids_current=False))]:
            with self.assertRaises(ValueError):
                settle(self.path,dict(self.report,**change))
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT held,spent FROM shadow_runs").fetchone(),(140,0))
        del self.report["snapshot_retained_us"]
        self.assertEqual(settle(self.path,self.report)["stored_mib_us"],0)

    def test_waive_incomplete_or_over_cap(self):
        rows = self.report["samples"]
        for i, change in enumerate([dict(at_ns=3100000000),dict(cpu_us=1),dict(cpu_us=30000000),
                                    dict(phase="cold"),dict(peak_bytes=1),dict(pids=True)]):
            run_id = f"{i:032x}"
            reserve(self.path,run_id)
            bad = dict(self.report,run_id=run_id,samples=rows[:-1]+[dict(rows[-1],**change)])
            invoice = settle(self.path,bad)
            self.assertEqual(invoice["status"],"waived")
            self.assertEqual(invoice["spent_u"],0)
            self.assertEqual(invoice["released_u"],140)
            self.assertEqual(invoice,settle(self.path,bad))
            with self.assertRaisesRegex(ValueError,"conflicting replay"):
                settle(self.path,dict(self.report,run_id=run_id))

    def test_terminal_evidence_and_limit_events(self):
        rows = self.report["samples"]
        for i, change in enumerate([
                dict(samples=rows[:2]+rows[3:]),
                dict(samples=rows[:-1]),
                dict(final=dict(pids_current=0,memory_events=dict(max=1))),
                dict(before_stop=dict(memory_events=dict(oom=1))),
                dict(samples=rows[:-1]+[dict(rows[-1],memory_events=dict(oom_kill=1))])]):
            run = f"{i:032x}"
            reserve(self.path,run)
            invoice = settle(self.path,dict(self.report,run_id=run,**change))
            self.assertEqual(invoice["status"],"waived")
            self.assertEqual(invoice["spent_u"],0)

    def test_concurrent_replay(self):
        reserve(self.path,self.run_id)
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            invoices = list(pool.map(lambda _:settle(self.path,self.report),range(12)))
        self.assertTrue(all(item==invoices[0] for item in invoices))
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT count(*), sum(spent) FROM shadow_runs").fetchone(),(1,7))

    def test_counter_mismatch(self):
        for i in range(4):
            run_id=f"{i:032x}"
            reserve(self.path,run_id)
            report=json.loads(json.dumps(self.report))
            report['run_id']=run_id
            if i==0:
                report['samples'][0]['cpu_us']=1
            elif i==1:
                report['final']['cpu_stat']['usage_usec']+=1
            else:
                report[['cold','restored'][i-2]]['cpu_us']+=1
            result=settle(self.path,report)
            self.assertEqual((result['status'],result['spent_u']),('waived',0))
