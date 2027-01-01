"""Verify the implementation cohort and calculate cost sensitivity without pricing it."""
import hashlib
import json
from pathlib import Path
from math import ceil

here=Path(__file__).resolve().parent
root=here.parents[1]


def quantile(rows,key,p):
    return sorted(r[key] for r in rows)[ceil(p*len(rows))-1]


def stats(rows,key):
    return ' / '.join(str(round(quantile(rows,key,p)/1000,1)) for p in (.5,.95))


def report():
    pooled=[]
    for mode in ('unprepared','prepared','staged','warm','parallel'):
        data=json.loads((here/f'current-{mode}.json').read_bytes())
        assert data['mode']==mode and not data['failures']
        for path,expected in data['source'].items():
            assert hashlib.sha256((root/path).read_bytes()).hexdigest()==expected,path
        rows=data['samples']
        assert len(rows)==4
        pooled.extend(rows)
        print(mode,'ready ms',stats(rows,'create_ready_us'),'VMM CPU ms',stats(rows,'vmm_cpu_us'),
              'controller RSS KiB',data['controller_sdk']['peak_rss_kib'])
    resumed=[r for r in pooled if 'resume_us' in r]
    print(len(resumed),'resumes',stats(resumed,'resume_us'),sum(r['resume_us']<500000 for r in resumed),'below 500 ms')
    print('Peak KiB',max(r['peak_kib'] for r in pooled))
    cpu=sum(r['vmm_cpu_us'] for r in pooled)/1e6
    spend=sum(r['spent_u'] for r in pooled)
    print('VMM CPU seconds',cpu,'shadow units',spend,'CPU only break-even USD/core hour',round(spend*0.0036/cpu,6))


if __name__=='__main__':
    report()
