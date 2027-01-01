"""Replay closure classifications, negative control and investment gates offline."""
import csv, json, shutil, subprocess, sys, tempfile
from pathlib import Path
if not __debug__:
    raise RuntimeError("assertions required")
base=Path(__file__).resolve().parent
root=base.parents[1]
sys.path[:0]=[str(root),str(root/'docs/vander')]
from model import example,jobs,scenarios
from economics.optimize import report
def read(name):
    with (base/name).open(encoding='utf8') as stream:
        return {row['id']:row for row in csv.DictReader(stream)}
req=read('requirements.csv')
old=read('../register.csv')
orders=read('work-orders.csv')
assert list(req)==list(old) and len(req)==81 and len(orders)==20
assert sum(r['prior_blocker']=='engineering' for r in req.values())==45
for key,r in req.items():
    assert r['prior']==old[key]['status'] and r['prior_blocker']==old[key]['blocker']
    assert (root/r['existing_path']).is_file() and (root/r['evidence']).is_file()
    assert r['workstream'] in orders and all(r.values()),key
    assert (r['status']=='Verified')==(r['blocker']=='verified')
for key,r in orders.items():
    assert (root/r['evidence']).is_file()
    if r['status']=='PASS':
        assert all(orders[dep]['status']=='PASS' for dep in r['depends'].split())
        assert all(t['status']=='Verified' for t in req.values() if t['workstream']==key)
matrix=(root/'docs/vander/architecture.md').read_text('utf8').splitlines()[10:14]
for row in matrix:
    cells=row.split('|')
    score=sum(int(n)*w for n,w in zip(cells[2:7],[25,25,20,15,15],strict=True))
    assert score==round(100*float(cells[7]))
assert example()['Vander']==356000 and [jobs(n) for n in (0,10,50,100)]==[358424,394024,536424,714424]
assert next(s for s in scenarios() if s['name']=='pilot full')['net_u']==-39702450
offers=report()
assert [o['margin_bp'] for o in offers['contracts']]==[3748,5582,-3610]
assert max(x['margin_bp'] for x in offers['scenarios'] if x['basis']=='physical')==2379
def sell(margin,matched,approved):
    return margin>=3000 and matched and approved
assert not sell(-1,True,True) and not sell(5582,False,False)
for f in base.glob('pg*.json'):
    for run in json.loads(f.read_text()):
        data=sorted(n for series in run['raw_us'] for n in series)
        assert len(data)==360 and run['percentiles_us']==[data[(360*p+99)//100-1] for p in (50,95,99)]
        assert abs(run['cycles_s']*run['elapsed_s']-360)<1e-6
with tempfile.TemporaryDirectory() as tmp:
    dst=Path(tmp)/'checkout'
    shutil.copytree(root,dst,ignore=shutil.ignore_patterns('.git','__pycache__'))
    with (dst/'README.md').open('ab') as fh:
        fh.write(b'\n')
    result=subprocess.run([sys.executable,'-B','docs/vander/verify.py'],cwd=dst,capture_output=True)
    assert result.returncode and b'manifest drift' in result.stderr,result.stderr
print('PASS register, scorecard, cost, no-sale, percentiles, W00 altered-copy rejection')
