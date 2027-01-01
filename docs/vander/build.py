"""Reproduce the public views from reviewed data. Run verify.py before publication."""
import json
from hashlib import sha256
from pathlib import Path
from model import scenarios,example,report

D=Path(__file__).resolve().parent
ROOT=D.parents[1]
def load(n):
    return json.loads((D/(n+'.json')).read_text('utf8'))

def render():
    w,r=load('orders'),load('requirements')
    data=dict(orders=w,requirements=r,decision=load('decision'),costs=scenarios(),example=example())
    html=(D/'view.txt').read_text('utf8').replace('__DATA__',json.dumps(data,ensure_ascii=False).replace('<','\\u003c'))
    lines=['# Work orders and acceptance matrix','',
           'Each order inherits the contract below. Estimates are engineer-days. V labels group features, dependencies determine order. All paths and commands are proposed except W00, W02 preflight and W16. Run from repository root.','',
           '1. Check predecessor evidence and prerequisites. Reuse the [source decision](sources.md) for each dependency, no third-party import before W01. New control surfaces implement [wire](api.json) and [state and storage](architecture.md) contracts. Schema changes are limited to named steps and listed migration files.','2. Add the specified fixture first, observe the expected failure before implementing the sequence, then run the named check and W00. Use synthetic tenants, offline inputs, zero incremental spend, no secrets or external messages. Real infrastructure and customer steps require separate release authorization.','3. Done means the owner files the tested SHA, profile, commands, raw fixture output, telemetry, cost, rollback rehearsal and independent sign-off against every mapped check. A blocked prerequisite leaves the order blocked. W00 checks the planning package only. Its delivery and review rows record release obligations, never prerequisites for local replay. A later engineering order must attach the corresponding implementation evidence. For each proposed Go check create the named Test function in the listed _test.go file of every selected package. Run with -v -count=1, require RUN and PASS for the named test in each package and reject skipped, cached, empty and no-test results. Inject the specified defect, observe failure, remove the mutation and rerun. For Node require a nonzero passing test count and the same negative control. For Python fixtures require explicit assertions. Apply numbered migrations only when their prerequisites are present. Keep parallel DDL independent and test a clean ordered install and forward recovery before integration.','',
           '## Dependency graph','','```mermaid','flowchart LR']
    for o in w:
        for dep in o['depends']:
            lines.append('  '+dep+' --> '+o['id'])
    lines+=['```','']
    for o in w:
        deps=', '.join('['+x+'](#'+x.lower()+')' for x in o['depends']) or 'none'
        lines+=['## '+o['id'],'',f"**{o['outcome']}** · {o['stage']} · {o['owner']} · {o['effort']} days",'',
                f"Depends on {deps}. {o['rationale']}.",'',
                '- Start with '+o['prerequisites']+'.',
                '- Paths '+', '.join('`'+x+'`' for x in o['paths']),
                '- '+o['steps']+'.',
                '- Run `'+o['command']+'`',
                '- '+o['fixture']+'.',
                '- Capture '+o['telemetry']+'.',
                '- '+o['rollback']+'.','',
                '|ID|Requirement|Disposition|Evidence or design|Verification / gate|',
                '|---|---|---|---|---|']
        for a in r:
            if a['order']==o['id']:
                lines.append('|{id}|{requirement}|{state}|[{reference}]({reference})|{verify}|'.format(**a))
        lines+=['']
    return {'dashboard.html':html,'results.md':report(),'orders.md':'\n'.join(lines)}

def manifest():
    files=[ROOT/'.gitattributes',ROOT/'README.md']+[p for p in D.rglob('*') if p.is_file() and p!=D/'manifest.txt' and '__pycache__' not in p.parts]
    return ''.join(sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(ROOT).as_posix()+'\n' for p in sorted(files,key=lambda item:item.relative_to(ROOT).as_posix()))

if __name__=='__main__':
    for f,t in render().items():
        (D/f).write_bytes(t.encode())
    (D/'manifest.txt').write_bytes(manifest().encode())
