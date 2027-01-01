"""Trusted qualification fixture only. Never evaluate client-supplied code."""
import json
import subprocess
import sys
import time
from .store import Problem

# Program and filenames are constants. File contents enter as data, never a module.
PROGRAM="""import json,os,sys,time
kind,data=json.load(sys.stdin)
if kind=='echo': print(data)
elif kind=='pwd': print(os.getcwd())
elif kind=='check':
    assert not os.path.exists('/etc/passwd')
    assert not os.path.exists('/home')
    assert os.environ.get('PWD','/workspace')=='/workspace'
    assert set(os.environ)<=set(['PATH','LC_CTYPE','LANG','PWD'])
    assert len(open('/proc/net/dev').read().splitlines())<=3
    print('isolated fixture')
elif kind=='wait': time.sleep(10)
elif kind in ('cat','quickstart'):
    with open('fixture','w') as f: f.write(data)
    with open('fixture') as f: saved=f.read()
    if kind=='cat': sys.stdout.write(saved)
    else:
        assert saved.strip() in ("print('ok')",'print("ok")')
        print('ok')
else: raise ValueError('unsupported fixture')
"""

def run(kind,data='',timeout=2):
    if sys.platform!='linux':
        raise Problem(503,'LINUX_REQUIRED')
    args=['/usr/bin/bwrap','--unshare-all','--die-with-parent','--new-session',
          '--cap-drop','ALL','--ro-bind','/usr','/usr','--symlink','usr/lib','/lib',
          '--symlink','usr/lib64','/lib64','--symlink','usr/bin','/bin',
          '--proc','/proc','--dev','/dev','--tmpfs','/workspace','--chdir','/workspace',
          '--clearenv','--setenv','PATH','/usr/bin','/usr/bin/python3','-I','-B','-S','-c',PROGRAM]
    start=time.monotonic_ns()
    try:
        result=subprocess.run(args,input=json.dumps([kind,data]).encode(),env={'PATH':'/usr/bin'},
                              capture_output=True,timeout=min(timeout,3))
    except subprocess.TimeoutExpired:
        raise Problem(503,'FIXTURE_TIMEOUT') from None
    except OSError:
        raise Problem(503,'LINUX_UNAVAILABLE') from None
    if result.returncode:
        raise Problem(503,'NAMESPACE_FAILED')
    return result.stdout.decode('utf8'),(time.monotonic_ns()-start)//1000
