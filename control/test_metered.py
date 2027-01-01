"""Linux-only one-shot supervisor integration with actual accounting."""
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from commercial.reconcile import ROLES, interval_events, message, reconcile
from . import intervals
from .evidence import archive
from .service import Service
from .store import DEFAULT, Problem, uid


@unittest.skipUnless(os.getenv("VANDER_RECOVERY_LINUX") == "1", "isolated Linux worker")
class Metered(unittest.TestCase):
    def test_reconcile_real_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"meter.db"
            task = "demo-task"
            s = Service(Path(tmp)/"control.db", uid(), mode="linux-dev")
            token = s.request("POST", "/v1/keys", s.owner, dict(task=task, project="demo",
                ttl_s=600, scopes=["run","read","stop","files"]), uid())[1]["token"]
            bid = s.request("POST", "/v1/sandboxes", token, dict(task=task, ttl_s=300,
                budget_u=500, template="python-v1"), uid())[1]["resource"]
            url = "/v1/sandboxes/"+bid
            signer = Ed25519PrivateKey.generate()
            root = intervals.create(path, signer)
            witness = Ed25519PrivateKey.generate()
            for i in range(2):
                if i:
                    new = Ed25519PrivateKey.generate()
                    intervals.rotate(path, root, signer, new)
                    signer = new
                oid = s.request("POST", url+"/commands", token, dict(
                    argv=["pwd"], timeout_s=3), uid(), '"1"')[1]["id"]
                config = dict(database=s.path, key=witness.private_bytes_raw().hex(),
                    meter=dict(path=str(path), root=root.hex(), key=signer.private_bytes_raw().hex()))
                result = json.loads(subprocess.check_output([sys.executable, "-B", "-m", "control.witness"],
                    input=json.dumps(config).encode(), timeout=15))
                self.assertEqual((result["operation"], result["state"]), (oid, "succeeded"))
                tip = result["checkpoint"]
                self.assertEqual(intervals.recover(path, root), tip)
            s.request("DELETE", url, token, key=uid())
            secret = os.urandom(32)
            invoice = archive(s, task, secret)
            version = invoice["version"]
            roles = {k: Ed25519PrivateKey.generate() for k in ROLES}
            keys = {k: v.public_key().public_bytes_raw() for k,v in roles.items()}
            events = interval_events(s,task,version,secret,roles["meter"],path,root,tip)
            self.assertEqual(len(events), 2)
            with self.assertRaisesRegex(Problem, "INTERVAL_CHECKPOINT"):
                interval_events(s,task,version,secret,roles["meter"],path,root,dict(tip,sequence=1))

            def sign(role, data):
                return dict(data=data,signature=roles[role].sign(message(role,task,version,data)))

            prices = sign("prices", {"from":"2020-01-01","until":"2100-01-01","rates":DEFAULT})
            residual = 0
            # Local processor fixture calculates charges only from independent intervals.
            for _, event in list(events):
                v = event["data"]["value"]
                charge, residual = divmod(residual+v["cpu"]*1024*25000+v["ram"]*8000,3600000000*1024)
                if charge:
                    payment = dict(id=v["id"],box=bid,day=v["day"],amount=charge,
                                   currency="USD-micro",status="succeeded",allocations={},live=False)
                    events.append(("processor",sign("processor",dict(event=uid(),value=payment))))
            report = reconcile(s,task,version,secret,keys,prices,events)
            self.assertEqual((report["status"],report["settled_u"]), ("matched",invoice["net_u"]))
