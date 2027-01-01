"""Offline evidence evaluator and non-mutating host preflight. Never starts a VM."""
import json, math, os, sys
from pathlib import Path

def host():
    if sys.platform != 'linux':
        raise SystemExit('HOLD Linux required')
    import fcntl, platform, stat
    print(platform.machine(), platform.release(), 'page',os.sysconf('SC_PAGE_SIZE'))
    if os.sysconf('SC_PAGE_SIZE')!=4096 or platform.machine()!='x86_64':
        raise SystemExit('HOLD wrong qualification profile')
    for p in ('/sys/fs/cgroup/cgroup.controllers','/dev/net/tun','/dev/kvm'):
        if not Path(p).exists():
            raise SystemExit('HOLD missing '+p)
    try:
        assert stat.S_ISCHR(os.stat('/dev/kvm').st_mode)
        fd=os.open('/dev/kvm',os.O_RDWR)
        try:
            if fcntl.ioctl(fd,0xae00,0)!=12:
                raise SystemExit('HOLD KVM API')
        finally:
            os.close(fd)
    except OSError as e:
        raise SystemExit('HOLD '+str(e))
    print('KVM API 12 accessible. No VM performance result.')

LIMITS={'warm':300000,'cold':1000000,'resume':500000}
def evaluate(rows):
    seen=set()
    groups={}
    for r in rows:
        k=(r['mode'],r['run'])
        uid=(k,r['trial'])
        assert k[0] in LIMITS and type(k[1]) is int and k[1] in range(1,6)
        assert uid not in seen and type(uid[1]) is int and 1<=uid[1]<=1000
        seen.add(uid)
        assert type(r['ok']) is bool and type(r['latency_us']) is int and r['latency_us']>=0
        groups.setdefault(k,[]).append(r['latency_us'] if r['ok'] else math.inf)
    assert len(groups)==15 and all(len(a)==1000 for a in groups.values()), 'incomplete'
    passed=True
    for k,a in sorted(groups.items()):
        a.sort()
        # two-sided 95% Wilson lower bound for fraction strictly under limit
        n=len(a)
        p=sum(t<LIMITS[k[0]] for t in a)/n
        z=1.96
        low=(p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n)
        print(k, 'p50/95/99 us', a[499], a[949], a[989], 'failures',a.count(math.inf),'lower',round(low,5))
        passed &= low>=0.95
    return passed

if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Use normal Python mode')
    if sys.argv[1:]==['host']:
        host()
    elif sys.argv[1:]==['selftest']:
        rows=[dict(mode=m,run=i,trial=j,ok=True,latency_us=100)
              for m in LIMITS for i in range(1,6) for j in range(1,1001)]
        assert evaluate(rows)
        for r in rows[:60]:
            r['ok']=False
        assert not evaluate(rows)
        print('Synthetic evaluator PASS only')
    else:
        with open(sys.argv[1],encoding='utf8') as f:
            if not evaluate([json.loads(line) for line in f]):
                raise SystemExit('HOLD latency')
        print('Latency statistics pass only. Audit raw evidence separately.')
