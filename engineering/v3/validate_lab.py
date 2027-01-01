"""Replay published non-production evidence. No KVM access."""
from pathlib import Path
import json,sys,tempfile
if not __debug__:
    raise SystemExit("enable assertions")
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]))
from lab.account import reserve,settle
from lab.series import summarize
for path in sorted(here.glob("serial-*.json"))+[here/"vsock-final.json"]:
    data=json.loads(path.read_bytes())
    assert data['production'] is False
    if 'attempted' not in data:
        continue
    if path.stem=='serial-rejected':
        assert data['attempted']==data['failures']==1 and not data['samples']
        continue
    rows=data['samples']
    assert data['succeeded']==data['attempted']==len(rows)==10 and data['failures']==0
    assert data['summary']==summarize(rows,data["profile"])
    assert all(0<=r['invoice.spent_u']<=140 for r in rows)
    differences=[abs(r['final.cpu_stat.usage_usec']-r['wait_cpu_us'])/r['wait_cpu_us'] for r in rows]
    print(path.stem,'max absolute CPU disagreement %.3f%%'%(100*max(differences)))
for path in sorted(here.glob('*-replay.json')):
    data=json.loads(path.read_bytes())
    assert data['kvm']==12 and data['vm_create'] and data['production'] is False
    assert data['jailer_used'] is False and data['files_removed']
    first,resumed,restored,later=data['ticks']
    assert resumed>first and later>restored>first
    assert data['cold']['reaped'] and data['restored']['reaped']
    if data['profile']=='wsl-trusted-vsock':
        assert all(data[k]>0 for k in ('cold_ping_us','resume_ping_us','restore_ping_us'))
    hold,receipt=data.pop('reservation'),data.pop('invoice')
    with tempfile.TemporaryDirectory() as d:
        db=Path(d)/'shadow'
        assert hold==reserve(db,data['run_id'])
        assert receipt==settle(db,data)==settle(db,data)
        assert receipt['status']=='settled' and receipt['held_u']==0
        print(path.stem,receipt['spent_u'],'shadow microdollars')
