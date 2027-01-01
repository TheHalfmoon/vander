"""Negative controls for development evidence extraction. Inputs here are synthetic."""
import json
import unittest
from . import qualify as q


class Report(unittest.TestCase):
    def setUp(self):
        builds = json.loads((q.HERE/"packages.json").read_bytes())
        self.details = dict(package_sha256=builds["current"]["sha256"],
                            previous_sha256=builds["previous"]["sha256"],
                            rejected_omissions=10, sandbox_states={"TERMINATED":5},
                            samples=1,net_u=1, external_predecessor=True, rollback_admission=True,
                            guest_exercised=True,desktop=True,restored=True,removed=True,
                            shared_browser_sdk=True,installed_catalog=True,idle_wake=True,
                            signed_return=True,guest_pty=True)
        self.lines = [f"Ran {n} tests in 0s\nOK" for n in q.COUNTS]
        self.lines.extend(["ℹ tests 14","ℹ pass 14","ℹ skipped 0","ℹ cancelled 0","ℹ fail 0","ℹ todo 0",
                           "PASS e2b-python@2.68.1 daytona-api@v0.190.0 firecracker-dev"])
        self.rows = [dict(reaped=True,deliveries=1,denials=4,production=False),
                     dict(replay=True,reference_cpu_us=1,usage=dict(cpu_us=1),count=1),
                     dict(replay=True,difference_u=0,cpu_delta_us=0,posted_u=1,shadow_u=1,count=1),
                     dict(removed=True,launch="HOLD",denied=1,throttled=1,delegation=dict(observed=True)),
                     self.details]

    def log(self):
        return "\n".join(self.lines+[json.dumps(r) for r in self.rows])

    def test_excludes_private_data(self):
        self.details["token"]="synthetic-secret"
        data=q.collect(self.log())
        self.assertNotIn("synthetic-secret",json.dumps(data))
        self.assertEqual((data["release"],data["python_executions"]),("HOLD",337))

    def test_partial(self):
        for source, bad in (("Ran 10 tests","Ran 9 tests"),("OK","OK (skipped=1)"),
                            ("ℹ skipped 0","ℹ skipped 1"),("PASS e2b","FAIL e2b")):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                q.collect(self.log().replace(source,bad,1))

    def test_installation(self):
        for key,value in dict(package_sha256="mismatch",shared_browser_sdk=False,
                              removed=False,samples="redact",sandbox_states={"READY":1}).items():
            old=self.details[key]
            self.details[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                q.collect(self.log())
            self.details[key]=old

    def test_empty_coverage(self):
        for index,key in ((1,"count"),(2,"count"),(4,"samples")):
            old=self.rows[index][key]
            self.rows[index][key]=0
            with self.subTest(index=index),self.assertRaises(ValueError):
                q.collect(self.log())
            self.rows[index][key]=old

    def test_drift(self):
        self.rows[2]["posted_u"]=2
        with self.assertRaises(ValueError):
            q.collect(self.log())
