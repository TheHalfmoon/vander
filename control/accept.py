"""Run the two real HTTP clients against a disposable loopback simulation."""
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from .__main__ import Server
from .store import uid
from .service import Service

def main():
    with tempfile.TemporaryDirectory() as tmp:
        owner=uid()
        with Server(Service(Path(tmp)/'lab.db',owner)) as server:
            port=server.server_port
            env=dict(os.environ,VANDER_URL=f'http://127.0.0.1:{port}',VANDER_OWNER=owner,VANDER_TEST_PORT=str(port))
            t=threading.Thread(target=server.serve_forever)
            t.start()
            try:
                for cmd in [[sys.executable,'-B','clients/e2e.py'],['node','clients/e2e.ts']]:
                    subprocess.run(cmd,env=env,timeout=45,check=True)
            finally:
                server.shutdown()
                t.join()
        if '--ui' in sys.argv:
            with Server(Service(Path(tmp)/'ui.db',owner)) as server:
                port=server.server_port
                env.update(VANDER_URL=f'http://127.0.0.1:{port}',VANDER_TEST_PORT=str(port))
                t=threading.Thread(target=server.serve_forever)
                t.start()
                try:
                    subprocess.run([sys.executable,'-B','web/accept.py'],env=env,timeout=90,check=True)
                finally:
                    server.shutdown()
                    t.join()

if __name__=='__main__':
    main()
