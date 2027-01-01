"""Standalone offline corruption checks for the two receipt examples."""
import subprocess as sp
from pathlib import Path
from tempfile import TemporaryDirectory
import json, sys, shutil

if not __debug__:
    raise SystemExit('Use normal Python mode')

with TemporaryDirectory(prefix='vander-replay-') as folder:
    d=Path(folder)
    for f in ['journey.ts','journey.py','journey.json','receipt.json','failure.json']:
     shutil.copy(Path(__file__).parent/f,d/f)
    def clients(expected):
     for cmd in [[sys.executable,'-B','journey.py'],['node','journey.ts']]:
      r=sp.run(cmd,cwd=d,capture_output=True)
      assert (r.returncode==0)==expected,(cmd,r)
    clients(True)
    receipt=d/'receipt.json'
    original=receipt.read_bytes()
    reordered=json.loads(original)
    reordered['attempts'].reverse()
    receipt.write_bytes(json.dumps(reordered).encode())
    clients(True)
    print('reversed attempts accepted by both')
    receipt.write_bytes(original)
    journey=d/'journey.json'
    normal=journey.read_bytes()
    exact=json.loads(normal)
    next(r for k,_,r in exact if k=='usage')['held_u']=49887
    journey.write_bytes(json.dumps(exact).encode())
    clients(True)
    print('exact shared cap accepted by both')
    journey.write_bytes(normal)
    for field in ['task_over','decreasing','overspend','premature','task','sandbox','date','amount','replay','lifecycle','poll','inspect','mixed','refund','cap']:
     f=d/('journey.json' if field in ['task_over','decreasing','overspend','premature','replay','lifecycle','poll','inspect','mixed'] else 'receipt.json')
     data=f.read_bytes()
     a=json.loads(data)
     if field in ('task_over','decreasing','overspend','premature'):
      current=next(r for name,_,r in a if name=='usage')
      if field=='task_over':current['held_u']=49888
      elif field=='decreasing':current.update(spent_u=171,cpu_us=10800000,ram_mib_us=44236800000)
      elif field=='overspend':current['held_u']=50000
      else:current['final']=True
     if field=='task':a['task']='wrong'
     if field=='sandbox':a['attempts'][0]['sandbox']='b'
     if field=='date':a['attempts'][0]['periods'][0]['utc_day']='2027-01-01'
     if field=='amount':a['attempts'][1]['periods'][0]['gross_u']=115
     if field=='replay':a[-2][2]['id']='another'
     if field=='lifecycle':
      for action,b,r in a:
       if 'resource' in r:r['resource']='c'
       if action=='inspect':r['id']='c'
     if field=='poll':a[2][2]['resource']='foreign'
     if field=='inspect':a[3][2]['id']='foreign'
     if field=='mixed':
      for action,b,r in a:
       if action in ['create','terminate']:r['resource']='c'
     if field=='refund':
      a['attempts'][0]['periods'][0]['refund_u']=0
      a['attempts'][1]['periods'][0]['refund_u']=28
     if field=='cap':a['cap_u']=200
     f.write_bytes(json.dumps(a).encode())
     clients(False)
     print(field,'rejected by both')
     f.write_bytes(data)
    clients(True)
