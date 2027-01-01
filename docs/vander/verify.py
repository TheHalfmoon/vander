"""Run offline with normal Python 3.11+ and Node 22.18 LTS or Node 24+. Fails without a runtime."""
import re,sys,subprocess,shutil
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import unquote
from graphlib import TopologicalSorter
from build import D,ROOT,load,render,manifest
from model import charge,H,example,scenarios

if not __debug__ or sys.version_info<(3,11):
    raise SystemExit('Use Python 3.11+ without optimization')
if not shutil.which('node'):
    raise SystemExit('Node 22.18+ LTS or 24+ required')
version=tuple(map(int,subprocess.check_output(['node','-v']).decode().strip()[1:].split('.')[:2]))
if not (version >= (24,0) or (22,18)<=version<(23,0)):
    raise SystemExit('Node 22.18+ LTS or 24+ required')
def validate_orders(w,r):
    def exact(a,pattern,keys,total):
        assert len(a)==total and len({x['id'] for x in a})==total
        assert all(x['id']==pattern%(n+int(total==71)) for n,x in enumerate(a))
        for x in a:
            assert set(x)==set(keys.split()),x['id']
            assert all(str(v).strip() for v in x.values()) and all(v or k=='depends' for k,v in x.items())
    exact(w,'W%02d','id owner stage effort depends outcome ar paths prerequisites steps command fixture telemetry rollback rationale',20)
    exact(r,'R%03d','id order state reference requirement verify',71)
    ids={x['id'] for x in w}
    assert ids=={x['order'] for x in r}
    assert {x['stage'] for x in w}=={'V'+str(i) for i in range(10)}
    assert all(isinstance(x['depends'],list) and set(x['depends'])<=ids for x in w)
    list(TopologicalSorter({x['id']:x['depends'] for x in w}).static_order())
    for order in w:
        for package in re.findall(r'go test (.*?)(?= -run)',order['command']):
            for token in package.split():
                assert any(Path(f).parent.as_posix()==token.removeprefix('./') and f.endswith('_test.go')
                           for f in order['paths']),(order['id'],token)
    by={o['id']:o for o in w}
    assert {'qualification/capture_test.go','qualification/hosted_restore_test.go','qualification/run_capture.py'}<=set(by['W17']['paths'])
    assert {'ledger/authorizer.go','control/operations.go','control/reserve_integration_test.go'}<=set(by['W05']['paths'])
    assert {'W01','W02','W08'}<=set(by['W04']['depends'])
    def span(k,upper):
        o=by[k]
        return float(o['effort'].split('–')[upper])+max((span(v,upper) for v in o['depends']),default=0)
    assert [[span(k,z) for z in (0,1)] for k in ['W06','W17','W10']]==[[23.5,38],[36.5,61],[41.5,69]]
    assert 'W17' in by['W10']['depends'] and 'W15' not in by['W18']['depends']
    assert len({x['requirement'] for x in r})==len(r)
    for a in r:
        assert a['state'] in {'recorded','gate','planned','deferred'}
        assert (D/a['reference']).is_file(),a
    decision=load('decision')
    assert set(decision['next'])<=ids and len(decision['readiness'])==4
    assert all((D/x[2]).is_file() for x in decision['risk'])
    assert all(x[2] in {'GO','CONDITIONAL GO','HOLD'} for x in decision['readiness'])

def wire():
    a=load('api')
    assert a['openapi']=='3.1.0'
    defs=a['components']['schemas']
    def resolve(s):
        if '$ref' not in s:
            return s
        assert s['$ref'].startswith('#/components/schemas/')
        return defs[s['$ref'].split('/')[-1]]
    def check(v,s):
        s=resolve(s)
        ty={dict:'object',list:'array',str:'string',int:'integer',bool:'boolean',type(None):'null'}[type(v)]
        assert ty in ([s['type']] if isinstance(s['type'],str) else s['type']),(v,s)
        if 'enum' in s:
            assert v in s['enum']
        if ty=='object':
            assert set(v)==set(s['properties'])==set(s['required'])
            for k in v:
                check(v[k],s['properties'][k])
        if ty=='integer':
            assert s.get('minimum',v)<=v<=s.get('maximum',v)
        if ty=='array':
            assert s.get('minItems',0)<=len(v)<=s.get('maxItems',len(v))
            if s.get('uniqueItems'):
                assert len(v)==len(set(v))
            for x in v:
                check(x,s['items'])
        if ty=='string':
            assert s.get('minLength',0)<=len(v)<=s.get('maxLength',len(v))
    ops={}
    for path,methods in a['paths'].items():
        assert path.startswith('/v1/')
        for method,op in methods.items():
            k=op['operationId']
            assert k not in ops
            assert {p['name'] for p in op['parameters'] if p['in']=='path'}==set(re.findall(r'\{(\w+)\}',path))
            if method!='get':
                assert any(p['name']=='Idempotency-Key' and p['required'] for p in op['parameters'])
            assert 'default' in op['responses']
            for b in [*op['responses'].values()]+([op['requestBody']] if 'requestBody' in op else []):
                for obj in b.get('content',{}).values():
                    resolve(obj['schema'])
            ops[k]=op
    assert len(ops)==17
    bill=load('receipt')
    check(bill,defs['Receipt'])
    assert bill['task']==load('journey')[1][1]['task']==load('journey')[0][1]['task']
    assert 'preview' not in defs['IssueKey']['properties']['scopes']['items']['enum']
    assert len({x['sandbox'] for x in bill['attempts']})==len(bill['attempts'])
    assert set(ops['revoke']['responses'])=={'204','default'}
    assert defs['Create']['properties']['budget_u']['minimum']==140
    check(load('failure'),defs['Usage'])
    fail=load('failure')
    assert fail['spent_u']==int(charge(fail['cpu_us'],fail['ram_mib_us'],fail['stored_mib_us']))==28
    ttl=defs['Create']['properties']['ttl_s']['maximum']
    assert 1800<=ttl==3600<28800
    assert next(x for x in load('requirements') if x['id']=='R067')['order']=='W18'
    assert ops['issue']['security']==ops['grant']['security']==ops['revoke']['security']==[{'ownerSession':[]}]
    trace=load('journey')
    interim,final=[x for k,_,x in trace if k=='usage']
    sandbox=trace[1][2]['resource']
    assert [x for x in bill['attempts'] if x['sandbox']==sandbox]
    prior=sum(p['gross_u'] for a in bill['attempts'] if a['sandbox']!=sandbox for p in a['periods'])
    assert prior+interim['spent_u']+interim['held_u']<=bill['cap_u']
    assert all(interim[k]<=final[k] for k in ('spent_u','cpu_us','ram_mib_us','stored_mib_us'))
    for k,body,out in trace:
        op=ops[k]
        if body is not None:
            check(body,op['requestBody']['content']['application/json']['schema'])
        else:
            assert 'requestBody' not in op
        result=next(v for code,v in op['responses'].items() if code.startswith('2'))
        check(out,next(iter(result['content'].values()))['schema'])
        if k=='usage':
            assert int(charge(out['cpu_us'],out['ram_mib_us'],out['stored_mib_us']))==out['spent_u']

def links():
    class Parser(HTMLParser):
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            assert 'src' not in a and tag not in ['iframe','link','object','embed']
            if 'href' in a:
                check(D,a['href'])
    def check(base,url):
        if url.startswith('https://'):
            return
        name,_,fragment=unquote(url).partition('#')
        target=(base/name).resolve() if name else current
        assert target.is_relative_to(ROOT) and target.is_file(),url
        if fragment:
            titles=re.findall(r'^#+ (.+)$',target.read_text('utf8'),re.M)
            assert fragment in [re.sub(r'[^\w -]','',t.lower()).replace(' ','-') for t in titles],url
    for current in [ROOT/'README.md',*D.glob('*.md')]:
        txt=current.read_text('utf8')
        assert txt.count('```')%2==0,current
        for url in re.findall(r'\[[^\]]*\]\(([^)\n]+)\)',txt):
            check(current.parent,url)
    html=(D/'dashboard.html').read_text('utf8')
    Parser().feed(html)
    assert not re.search('https?://|fetch\\(|XMLHttpRequest',html)
    for url in re.findall(r"link\('([^']+)'",html):
        check(D,url.rstrip('#'))

def main():
    w,r=load('orders'),load('requirements')
    validate_orders(w,r)
    wire()
    links()
    assert len(scenarios())==14 and example()['Vander']==356000
    for f,t in render().items():
        assert (D/f).read_bytes()==t.encode(),'stale '+f
    for cmd in [[sys.executable,'-B','tests.py'],[sys.executable,'-B','journey.py'],['node','journey.ts'],[sys.executable,'-B','bench.py','selftest']]:
        res=subprocess.run(cmd,cwd=D,capture_output=True)
        assert res.returncode==0,(cmd,res.stdout[-400:],res.stderr[-900:])
        if 'journey' in cmd[-1]:
            assert res.stdout.decode().splitlines()==['ok','closed 114','closed 28','injected failure cleaned']
    assert (D/'manifest.txt').read_bytes()==manifest().encode(),'manifest drift'
    print(f'PASS {len(r)} requirements, {len(w)} orders, 17 operations, 14 mixes, 8 tests, 2 client replays, latency selftest, links, generated views and manifest')
if __name__=='__main__':
    main()
