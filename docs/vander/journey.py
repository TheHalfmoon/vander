"""Offline typed-by-contract replay only. Never runs guest commands."""
from pathlib import Path
import json

def run(fail=False):
    rows=json.loads(Path(__file__).with_suffix('.json').read_text())
    def call(name, body=None):
        action,expected,response=rows.pop(0)
        assert (name,body)==(action,expected)
        if name in {'poll','inspect','exec','write','pause','resume','terminate'}:
            assert response['id' if name=='inspect' else 'resource']==op['resource']
            if name!='inspect':
                assert response['error'] is None
                assert response['status']==('pending' if name=='exec' and body['argv'][0]=='python' else 'succeeded')
        return response
    key=call('issue',dict(project='demo',task='demo-task',scopes=['run','files','read','stop'],ttl_s=900))
    assert key['token']
    spec=dict(task='demo-task',template='python-v1',budget_u=50000,ttl_s=600)
    op=call('create',spec)
    stop_key='stop-'+op['resource']
    try:
        assert op['status']=='pending' and op['error'] is None
        assert call('poll')['id']==op['id'] and call('inspect')['state']=='READY'
        call('write',dict(path='hello.py',text="print('ok')"))
        call('exec',dict(argv=['pip','install','--no-index','--find-links=/wheels','idna==3.10'],timeout_s=30))
        call('exec',dict(argv=['python','hello.py'],timeout_s=10))
        if fail:
            del rows[:-3]
            rows[-1][2]=json.loads(Path(__file__).with_name('failure.json').read_text())
            raise TimeoutError('injected')
        print(call('events')['data'].strip())
        assert call('events')['exit_code']==0
        interim=call('usage')
        assert interim['final'] is False
        assert min(interim['spent_u'],interim['held_u'])>=0
        assert interim['spent_u']+interim['held_u']<=spec['budget_u']
        call('pause')
        assert call('inspect')['state']=='PAUSED'
        call('resume')
        assert call('inspect')['state']=='READY'
    finally:
        # Simulate lost DELETE acknowledgement, replay with the same key.
        requests=[]
        def mock_delete(k):
            requests.append(k)
            return call('terminate')
        lost=mock_delete(stop_key)
        replay=mock_delete(stop_key)
        assert requests==[stop_key,stop_key] and lost==replay
        assert replay['resource']==op['resource'] and replay['status']=='succeeded'
        receipt=call('usage')
        assert not rows and receipt['final'] and not receipt['held_u'] and receipt['spent_u']<=spec['budget_u']
        assert receipt['spent_u']==(28 if fail else 114)
        assert not fail or receipt['stored_mib_us']==0
        print('closed',receipt['spent_u'])
    return receipt,spec,op['resource'],interim

if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Use normal Python mode')
    final,spec,created,interim=run()
    try:
        run(True)
    except TimeoutError:
        print('injected failure cleaned')
    else:
        raise AssertionError('missing failure')


    bill=json.loads(Path(__file__).with_name('receipt.json').read_text())
    assert bill['task']==spec['task'] and spec['budget_u']<=bill['cap_u']==50000
    assert created!='a'
    assert (bill['tariff'],bill['cpu_u_per_hour'],bill['ram_u_per_gib_hour'],bill['stored_u_per_gib_hour'])==('shadow-v1',25000,8000,150)
    expected={'a':[('2026-12-31',28,28),('2027-01-01',28,28)],created:[('2027-01-01',114,0)]}
    for attempt in bill['attempts']:
        assert [(x['utc_day'],x['gross_u'],x['refund_u']) for x in attempt['periods']]==expected[attempt['sandbox']]
    assert len({a['sandbox'] for a in bill['attempts']})==len(bill['attempts'])==2
    matched=[a for a in bill['attempts'] if a['sandbox']==created]
    assert len(matched)==1
    completed=matched[0]['periods']
    # Sequential fixture: every other attempt already closed. Refunds do not replenish the task cap.
    prior=sum(line['gross_u'] for a in bill['attempts'] if a['sandbox']!=created for line in a['periods'])
    assert prior+interim['spent_u']+interim['held_u']<=bill['cap_u']
    for name in ('spent_u','cpu_us','ram_mib_us','stored_mib_us'):
        assert 0<=interim[name]<=final[name]
    assert interim['spent_u']==57 and interim['cpu_us']==3600000
    assert interim['ram_mib_us']==14745600000 and interim['stored_mib_us']==0
    for k in ('ram_mib_us','cpu_us','stored_mib_us'):
        assert sum(line[k] for line in completed)==final[k]
    assert sum(line['gross_u'] for line in completed)==final['spent_u']
    assert all(len({line['utc_day'] for line in x['periods']})==len(x['periods']) for x in bill['attempts'])
    net=0
    rows=[x for attempt in bill['attempts'] for x in attempt['periods']]
    assert sum(x['gross_u'] for x in rows)==170
    for x in rows:
        num=(x['cpu_us']*1024*bill['cpu_u_per_hour']+x['ram_mib_us']*bill['ram_u_per_gib_hour']
             +x['stored_mib_us']*bill['stored_u_per_gib_hour'])
        assert divmod(num,1024*3600000000)==(x['gross_u']+x['absorbed_u'],x['residual'])
        assert x['refund_u']<=x['gross_u']
        net+=x['gross_u']-x['refund_u']
    assert net==bill['net_u']==114 and sum(x['gross_u'] for x in rows)<=bill['cap_u']
