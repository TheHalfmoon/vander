"""Opt-in end-to-end local console, Python and MCP test."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


@unittest.skipUnless(os.getenv("VANDER_NODE_GUEST")=="1","requires a trusted development host")
class Live(unittest.TestCase):
    def test_routes(self):
        from clients.catalog_guest import GuestCatalog
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"templates.db"
            args = [sys.executable,"-B","-m","clients.catalog_guest",str(path)]
            sdk = GuestCatalog(os.environ["VANDER_CELL_ASSETS"],path)
            def cli(*parts):
                return json.loads(subprocess.check_output(args+list(parts),timeout=75))
            self.assertEqual(cli("install","python3","1"),21)
            self.assertEqual(sdk.change("install","node",1),21)
            self.assertEqual(cli("run")["scores"],dict(node=21,python3=21))
            self.assertEqual(sdk.change("upgrade","node",2),42)
            self.assertEqual(sdk.run()["scores"],dict(node=42,python3=21))
            self.assertEqual(cli("rollback","node"),21)
            requests = [("initialize",{}),("tools/list",{}),
                        ("tools/call",dict(name="catalog_score",arguments={"command":"invalid"})),
                        ("tools/call",dict(name="catalog_score",arguments={}))]
            data = "".join(json.dumps(dict(jsonrpc="2.0",id=i,method=m,params=p))+"\n"
                           for i,(m,p) in enumerate(requests))
            replies = [json.loads(line) for line in subprocess.check_output(
                args+["mcp"],input=data,text=True,timeout=75).splitlines()]
            self.assertEqual(replies[1]["result"]["tools"][0]["name"],"catalog_score")
            self.assertIn("error",replies[2])
            result = json.loads(replies[3]["result"]["content"][0]["text"])
            self.assertEqual(result["scores"],dict(node=21,python3=21))
            self.assertTrue(result["reaped"])
