"""Run inside a clean checkout on Ubuntu with Go. Mutate disposable copies only."""
from pathlib import Path
import shutil, subprocess, tempfile, os
if not __debug__:
    raise RuntimeError("assertions required")
root=Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory() as d:
    work=Path(d)
    for name in ('control','ledger','docs','runner'):
        shutil.copytree(root/name,work/name)
    shutil.copyfile(root/'go.mod',work/'go.mod')
    for file,old,new,test,packages in [
        ('service.py',"old['fingerprint']==fp","True",'TestOperation',['control']),
        ('store.py','self.hold=max(140','self.hold=max(141','TestCap',['control','ledger'])]:
        p=work/'control'/file
        source=p.read_text()
        assert source.count(old)==1
        for broken in (True,False):
            p.write_text(source.replace(old,new) if broken else source)
            for package in packages:
                result=subprocess.run(['go','test','-count=1','-v','./'+package,'-run','^'+test+'$'],
                    cwd=d,capture_output=True,text=True,timeout=90,
                    env=dict(os.environ,VANDER_GO_PG='',GOPROXY='off',GOTOOLCHAIN='local'))
                out=result.stdout+result.stderr
                assert ('--- FAIL: ' if broken else '--- PASS: ')+test+' ' in out and (result.returncode!=0)==broken,out
                if broken:
                    assert ('missing hold' if test=='TestCap' and package=='control' else
                            'held=141' if test=='TestCap' else '409') in out,out
                print(package,test,'mutant rejected' if broken else 'clean pass')
