"""Offline typed-by-contract replay only. Never runs guest commands."""
from pathlib import Path
import json

def run(fail=False):
    rows=json.loads(Path(__file__).with_suffix('.json').read_text())
    def call(name, body=None):
        action,expected,response=rows.pop(0)
        assert (name,body)==(action,expected)
        return response
    key=call('issue',dict(project='demo',scopes=['run','files','read','stop'],ttl_s=900))
    assert key['token']
    spec=dict(task='demo-task',template='python-v1',budget_u=50000,ttl_s=600)
    op=call('create',spec)
    try:
        assert call('poll')['id']==op['id'] and call('inspect')['state']=='READY'
        call('write',dict(path='hello.py',text="print('ok')"))
        call('exec',dict(argv=['pip','install','--no-index','--find-links=/wheels','idna==3.10'],timeout_s=30))
        call('exec',dict(argv=['python','hello.py'],timeout_s=10))
        if fail:
            del rows[:-2]
            raise TimeoutError('injected')
        print(call('events')['data'].strip())
        assert call('events')['exit_code']==0
        assert call('usage')['spent_u']<spec['budget_u']
        call('pause')
        assert call('inspect')['state']=='PAUSED'
        call('resume')
        assert call('inspect')['state']=='READY'
    finally:
        assert call('terminate')['resource']==op['resource']
        receipt=call('usage')
        assert not rows and receipt['final'] and not receipt['held_u'] and receipt['spent_u']<=spec['budget_u']
        print('closed',receipt['spent_u'])

if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Use normal Python mode')
    run()
    try:
        run(True)
    except TimeoutError:
        print('injected failure cleaned')
    else:
        raise AssertionError('missing failure')
