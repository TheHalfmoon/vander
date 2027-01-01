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
            rows[-1][2]=json.loads(Path(__file__).with_name('failure.json').read_text())
            raise TimeoutError('injected')
        print(call('events')['data'].strip())
        assert call('events')['exit_code']==0
        assert call('usage')['spent_u']<spec['budget_u']
        call('pause')
        assert call('inspect')['state']=='PAUSED'
        call('resume')
        assert call('inspect')['state']=='READY'
    finally:
        # Simulate lost DELETE acknowledgement, replay with the same key.
        closed={}
        def stop(k):
            if k not in closed:
                closed[k]=call('terminate')
            return closed[k]
        stop('stop-b')
        assert stop('stop-b')['resource']==op['resource'] and len(closed)==1
        receipt=call('usage')
        assert not rows and receipt['final'] and not receipt['held_u'] and receipt['spent_u']<=spec['budget_u']
        assert receipt['spent_u']==(28 if fail else 114)
        assert not fail or receipt['stored_mib_us']==0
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


    bill=json.loads(Path(__file__).with_name('receipt.json').read_text())
    net=0
    for x in bill['attempts']:
        num=(x['cpu_us']*1024*bill['cpu_u_per_hour']+x['ram_mib_us']*bill['ram_u_per_gib_hour']
             +x['stored_mib_us']*bill['stored_u_per_gib_hour'])
        assert divmod(num,1024*3600000000)==(x['gross_u']+x['absorbed_u'],x['residual'])
        assert x['refund_u']<=x['gross_u']
        net+=x['gross_u']-x['refund_u']
    assert net==bill['net_u']==114 and sum(x['gross_u'] for x in bill['attempts'])<=bill['cap_u']
