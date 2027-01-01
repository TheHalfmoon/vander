"""Linux namespace qualification only, no KVM claims."""
import json
import os
import platform
import resource
import tempfile
import threading
import subprocess
import sys
from pathlib import Path
from .linux import run
from .service import Service,Problem,uid
from .__main__ import Server

def main():
    if not __debug__:
        raise RuntimeError('Enable assertions')
    assert run('check')[0]=='isolated fixture\n'
    try:
        run('wait',timeout=0.3)
    except Problem as p:
        assert p.body['code']=='FIXTURE_TIMEOUT'
    else:
        raise RuntimeError('timeout not enforced')
    with tempfile.TemporaryDirectory() as tmp:
        owner=uid()
        app=Service(Path(tmp)/'db',owner)
        app.linux=True
        with Server(app) as server:
            t=threading.Thread(target=server.serve_forever)
            t.start()
            try:
                subprocess.run([sys.executable,'-B','clients/e2e.py'],check=True,
                    env=dict(os.environ,VANDER_OWNER=owner,VANDER_URL=f'http://127.0.0.1:{server.server_port}'))
            finally:
                server.shutdown()
                t.join()
    before=resource.getrusage(resource.RUSAGE_CHILDREN)
    samples=[]
    for _ in range(100):
        text,us=run('quickstart',"print('ok')")
        assert text=='ok\n'
        samples.append(us)
    after=resource.getrusage(resource.RUSAGE_CHILDREN)
    vals=sorted(samples)
    print(json.dumps(dict(mode='trusted-linux-process',kernel=platform.release(),arch=platform.machine(),
        python=platform.python_version(),samples_us=samples,p50=vals[49],p95=vals[94],p99=vals[98],
        cpu_ms=round(1000*(after.ru_utime+after.ru_stime-before.ru_utime-before.ru_stime)),
        cumulative_child_peak_kib=after.ru_maxrss,blocks_in=after.ru_inblock-before.ru_inblock,
        blocks_out=after.ru_oublock-before.ru_oublock,failures=0)))

if __name__=='__main__':
    main()
