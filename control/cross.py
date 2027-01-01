"""Windows clients and Edge exercising WSL2 Ubuntu over loopback."""
import os
import sys
import secrets
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

def host():
    from .service import Service
    from .__main__ import Server
    with tempfile.TemporaryDirectory() as tmp:
        app=Service(Path(tmp)/'db',input().strip(),mode='linux-dev')
        with Server(app) as server:
            t=threading.Thread(target=server.serve_forever)
            t.start()
            print(server.server_port,flush=True)
            try:
                import select
                select.select([sys.stdin],[],[],160)
            finally:
                server.shutdown()
                t.join()

def test(*commands):
    owner=secrets.token_hex(32)
    with subprocess.Popen(['wsl','-d','Ubuntu','--exec','python3','-B','-m','control.cross','host'],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
        try:
            proc.stdin.write(owner+'\n')
            proc.stdin.flush()
            port=int(proc.stdout.readline())
            url=f'http://127.0.0.1:{port}'
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(12):
                try:
                    with opener.open(url+'/openapi.json',timeout=1) as r:
                        assert r.status==200
                    break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError('WSL localhost forwarding unavailable')
            env=dict(os.environ,VANDER_URL=url,VANDER_TEST_PORT=str(port),VANDER_OWNER=owner,
                     VANDER_TEST_AR='1',VANDER_MEASURED='1')
            for cmd in commands:
                subprocess.run(cmd,env=env,timeout=65,check=True)
        finally:
            proc.stdin.close()
            proc.wait(timeout=15)
        assert proc.returncode==0

if __name__=='__main__':
    if sys.argv[1:]==['host']:
        host()
    else:
        test([sys.executable,'-B','web/accept.py'],['node','clients/e2e.ts'])
