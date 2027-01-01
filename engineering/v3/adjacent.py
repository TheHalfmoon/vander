"""Run from V3, passing a trusted archive of the verified V2 branch."""
from pathlib import Path
import subprocess,sys,tempfile,sqlite3,hashlib
from contextlib import closing
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root))
from distribution import manage
if not __debug__ or len(sys.argv)!=2:
    raise SystemExit('Use normal Python and provide a trusted ef1b262 archive directory')
old=Path(sys.argv[1]).resolve(strict=True)
manage.check_v2((old/'control/schema.sql').read_bytes())
with tempfile.TemporaryDirectory() as d:
    db=Path(d)/'legacy.db'
    subprocess.run([sys.executable,'-B','-E','-s','-c',"""
from control.service import Service
from control.operator import drain
from control.store import uid
import sys
owner=uid()
s=Service(sys.argv[1],owner)
key=s.request('POST','/v1/keys',owner,dict(project='demo',task='demo-task',scopes=['run'],ttl_s=600),'issue')[1]['token']
box=s.request('POST','/v1/sandboxes',key,dict(task='demo-task',template='python-v1',ttl_s=600,budget_u=500),'new')[1]['resource']
s.request('POST','/v1/sandboxes/'+box+'/commands',key,dict(argv=['pwd'],timeout_s=1),'cmd','"1"')
drain(s)
""",str(db)],cwd=old,check=True)
    digest=manage.checksum(db)
    out=db.with_name('upgrade.db')
    try:
        manage.snapshot(db,out,'0'*64,migrate_v2=True)
    except ValueError:
        assert not out.exists()
    else:
        raise AssertionError('tampered digest')
    manage.snapshot(db,out,digest,migrate_v2=True)
    assert manage.checksum(db)==digest
    with closing(sqlite3.connect(db)) as a,closing(sqlite3.connect(out)) as b:
        manage.validate_db(b)
        assert list(a.execute('SELECT * FROM journal ORDER BY id'))==list(b.execute('SELECT * FROM journal ORDER BY id'))
        assert b.execute('SELECT sum(debit) FROM journal').fetchone()[0]>0
        assert b.execute('SELECT min(revoked) FROM credentials').fetchone()==(1,)
        assert b.execute('SELECT count(*) FROM movements').fetchone()==(0,)
print('PASS V2 service debit, drain, bad digest rejection, unchanged source, journal parity and revocation')
