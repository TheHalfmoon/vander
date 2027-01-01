"""One offline guest fixture. No user disk, commands, network or control-plane keys."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import resource
import threading
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPConnection

from runtime.contract import validate
from runtime.firecracker import Peer, UnixAPI
from supply.origin import LOCK
from .initrd import build
from .scope import delegated, own_unit
from supply.dev_assets import ELF_PIN, KERNEL

MIB=1024**2
RAM=256
ROOT=Path(__file__).resolve().parent

def require(condition,message):
    if not condition:
        raise RuntimeError(message)

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def stage(source,dest,expected,executable=False):
    require(source.is_file() and not source.is_symlink() and source.stat().st_size<128*MIB,'artifact path')
    with source.open('rb') as src,dest.open('xb') as dst:
        shutil.copyfileobj(src,dst)
    require(digest(dest)==expected,'artifact mismatch')
    dest.chmod(0o500 if executable else 0o400)

def elapsed(start):
    return (time.monotonic_ns()-start)//1000

class Fixture:
    def __init__(self,proc,root,name,nonce):
        self.process=proc
        self.root=root
        self.peer=Peer(root,os.getuid(),proc.pid)
        self.name=name
        self.nonce=nonce
        self.console=root/(name+'.log')

    def state(self,expected):
        info=UnixAPI(self.peer).request('GET','/',None)
        require((info['id'],info['state'],info['vmm_version'])==(self.name,expected,'1.19.0'),'instance state')

    def _send(self,method,path,data):
        accepted=validate(method,path,data)
        conn=HTTPConnection('localhost',timeout=4)
        conn.sock=self.peer.connect('api.socket')
        conn.sock.settimeout(4)
        try:
            conn.request(method,path,json.dumps(data).encode(),{'Content-Type':'application/json'})
            with conn.getresponse() as r:
                if r.status not in accepted:
                    raise RuntimeError(f'{path} {r.status} {r.read(512)!r}')
        finally:
            conn.close()

    def ping(self):
        # Receive only a fresh bounded challenge response from our VMM.
        start=time.monotonic_ns()
        while self.process.poll() is None and elapsed(start)<3000000:
            try:
                UnixAPI(self.peer).ready()
                duration=elapsed(start)
                require(duration<3000000,'vsock handshake deadline')
                return duration
            except (FileNotFoundError,ConnectionRefusedError,ConnectionResetError):
                time.sleep(.01)
        raise RuntimeError('vsock handshake deadline')

    def boot(self,linked=False):
        self._send('PUT','/machine-config',dict(vcpu_count=1,mem_size_mib=RAM,smt=False))
        self._send('PUT','/boot-source',dict(kernel_image_path='kernel',initrd_path='initrd',
                   boot_args='console=ttyS0,115200 reboot=k panic=1 pci=off quiet rdinit=/init vander.nonce='+self.nonce))
        if linked:
            self._send('PUT','/vsock',dict(guest_cid=3,uds_path='guest.sock'))
        self._send('PUT','/actions',dict(action_type='InstanceStart'))
        self.state('Running')

    def pause(self):
        self._send('PATCH','/vm',dict(state='Paused'))
        self.state('Paused')

    def resume(self):
        self._send('PATCH','/vm',dict(state='Resumed'))
        self.state('Running')

    def save(self):
        self._send('PUT','/snapshot/create',dict(snapshot_type='Full',snapshot_path='state',
                   mem_file_path='memory',sync_snapshot_files=True))
        self.state('Paused')

    def load(self):
        self._send('PUT','/snapshot/load',dict(snapshot_path='state',resume_vm=False,
                   mem_backend=dict(backend_type='File',backend_path='memory')))
        self.state('Paused')

    def ticks(self):
        data=self.console.read_bytes().decode('ascii','replace')
        seq=[int(n) for n in re.findall(r'^VANDER_TICK '+self.nonce+r' ([0-9]+)\r?\n',data,re.M)]
        require(all(y==x+1 for x,y in zip(seq,seq[1:])),'out-of-order serial ticks')
        return seq

    def restored_ok(self):
        require('VANDER_READY' not in self.console.read_text(errors='replace'),'guest rebooted')

    def wait(self,previous=None):
        deadline=time.monotonic()+12
        while time.monotonic()<deadline and self.process.poll() is None:
            require(self.console.stat().st_size<2*MIB,'serial limit')
            data=self.console.read_bytes().decode('ascii','replace')
            if previous is None:
                if re.search(r'^VANDER_READY '+self.nonce+r'\r?\n',data,re.M):
                    return
            else:
                seq=self.ticks()
                if seq and seq[-1]>previous:
                    return seq[-1]
            time.sleep(.01)
        raise RuntimeError('guest readiness or progression timeout')

def await_listener(guest,start):
    while guest.process.poll() is None and elapsed(start)<3000000:
        try:
            guest.state('Not started')
            return
        except (ConnectionRefusedError,FileNotFoundError):
            time.sleep(.005)
    raise RuntimeError('API unavailable')

@contextmanager
def instance(scope,root,name,nonce,report):
    sock=root/'api.socket'
    require(not sock.exists(),'unexpected API socket')
    start=time.monotonic_ns()
    log=root/(name+'.log')
    (root/(name+'.vmm')).touch(exist_ok=False)
    with log.open('xb') as out,(root/(name+'.err')).open('xb') as errors:
        # The single-use bootstrap cannot exec the VMM before cgroup membership.
        gate='IFS= read -r permit && [ "$permit" = 1 ] && exec ./firecracker --api-sock api.socket --id "$1" --log-path "$1.vmm"'
        proc=subprocess.Popen(['/bin/dash','-c',gate,'fixture',name],
                              cwd=root,stdin=subprocess.PIPE,stdout=out,stderr=errors,env={'LANG':'C'})
        try:
            scope.attach(proc.pid)
            proc.stdin.write(b'1\n')
            proc.stdin.close()
            guest=Fixture(proc,root,name,nonce)
            await_listener(guest,start)
            report['api_us']=elapsed(start)
            yield guest
        except BaseException:
            print((root/(name+'.err')).read_bytes()[-500:].decode('ascii','replace').replace(nonce,'[nonce]'),file=sys.stderr)
            print(log.read_bytes()[-1400:].decode('ascii','replace').replace(nonce,'[nonce]'),file=sys.stderr)
            raise
        finally:
            stop=time.monotonic_ns()
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
            if not proc.stdin.closed:
                proc.stdin.close()
            report.update(reaped=True,exit=proc.returncode,stop_us=elapsed(stop))
            sock.unlink(missing_ok=True)

def bounded_unit():
    unit,_=own_unit()
    props=subprocess.check_output(['/usr/bin/systemctl','--user','show',unit.name,'-p',
                                   'RuntimeMaxUSec,KillMode,TimeoutStopUSec'],text=True,timeout=3,
                                   env=dict(os.environ,LC_ALL='C'))
    require(set(props.splitlines())=={'RuntimeMaxUSec=1min','KillMode=control-group','TimeoutStopUSec=2s'},'require RuntimeMaxSec=60s, TimeoutStopSec=2s and group kill')

def clean(scope):
    data=scope.measure()
    io=data['io']
    data['io']=dict(requested=io['requested'],enabled=io['enabled'],
                    by_depth=list(io['available'].values()))
    require(not data['memory_events']['oom_kill'] and not data['pids_events']['max'],'limit hit')
    return data

@contextmanager
def sampling(scope,report):
    phase=['cold']
    done=threading.Event()
    errors=[]
    origin=time.monotonic_ns()
    report['samples']=[]
    lock=threading.Lock()
    def sample():
        with lock:
            collect()
    def collect():
        reading=clean(scope)
        owners=(scope.vmm/'cgroup.procs').read_text().split()
        require(not owners or owners==[str(scope.attached)],'unexpected scope member')
        report['samples'].append(dict(at_ns=time.monotonic_ns()-origin,phase=phase[0],
            cpu_us=reading['cpu_stat']['usage_usec'],memory_bytes=reading['memory_current_bytes'],
            peak_bytes=reading['memory_peak_bytes'],pids=reading['pids_current']))
    def watch():
        try:
            while not done.wait(.1):
                sample()
        except BaseException as exc:
            errors.append(exc)
            # Kill only the pinned transient leaf on measurement loss.
            (scope.vmm/'cgroup.kill').write_text('1')
    sample()
    monitor=threading.Thread(target=watch)
    monitor.start()
    try:
        yield phase,sample
    finally:
        done.set()
        monitor.join(2)
        require(not monitor.is_alive() and not errors,'sampling failed')
        sample()

def trial(assets,run_id,linked=False):
    require(os.getuid()!=0 and os.uname().machine=='x86_64','unprivileged x86_64 Linux required')
    from supply.provenance import verify_assets, verify_initrd
    verify_assets(assets, require_modules=linked)
    bounded_unit()
    available=int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])
    require(available>=2*1024*1024 and shutil.disk_usage('/tmp').free>768*MIB,'insufficient headroom')
    with open('/dev/kvm','rb+',buffering=0) as kvm:
        require(fcntl.ioctl(kvm,0xae00,0)==12,'KVM API')
        os.close(fcntl.ioctl(kvm,0xae01,0))
    report=dict(run_id=run_id,profile='wsl-trusted-fixture',production=False,kvm=12,vm_create=True,
                host_kernel=os.uname().release,available_kib=available,guest_mib=RAM,vcpu=1,
                cold={},restored={},jailer_used=False)
    with delegated() as scope,tempfile.TemporaryDirectory(prefix='vander-lab-',dir='/tmp') as tmp:
        root=Path(tmp)
        for tool in ('firecracker','jailer'):
            stage(assets/tool,root/tool,LOCK['members'][tool+'-v1.19.0-x86_64'],True)
            version=subprocess.check_output([root/tool,'--version'],cwd=root,env={'LANG':'C'},timeout=3)
            require(b'1.19.0' in version,'release version')
            report[tool]=version.splitlines()[0].decode()
        kernel=json.loads((ROOT/'kernel.json').read_bytes())
        require(kernel==dict(package='linux-image-'+KERNEL,sha256=ELF_PIN),'unexpected kernel pin')
        stage(assets/'vmlinux',root/'kernel',kernel['sha256'])
        report['kernel_sha256']=digest(root/'kernel')
        if linked:
            from supply.dev_modules import module_files
            report['profile']='wsl-trusted-vsock'
            private=root/'modules'
            private.mkdir()
            for source in module_files(assets/'modules'):
                shutil.copyfile(source,private/source.name)
            modules=module_files(private)
            require(bool(modules),'missing guest modules')
            build(root/'initrd',modules=modules)
        else:
            build(root/'initrd')
        report['initrd_sha256']=verify_initrd(root/'initrd', workload=False if linked else None)
        nonce=secrets.token_hex(16)
        def child_cost():
            usage=resource.getrusage(resource.RUSAGE_CHILDREN)
            return round((usage.ru_utime+usage.ru_stime)*1e6)
        baseline=child_cost()
        with sampling(scope,report) as (phase,sample):
            start=time.monotonic_ns()
            with instance(scope,root,'cold',nonce,report['cold']) as guest:
                sample()
                guest.boot(linked)
                guest.wait()
                if linked:
                    report['cold_ping_us']=guest.ping()
                report['ready_us']=elapsed(start)
                guest.wait(-1)
                guest.pause()
                first=guest.ticks()[-1]
                start=time.monotonic_ns()
                guest.save()
                saved=time.monotonic_ns()
                report['snapshot_us']=elapsed(start)
                guest.resume()
                second=guest.wait(first)
                if linked:
                    report['resume_ping_us']=guest.ping()
                report['before_stop']=clean(scope)
            sample()
            report['cold']['cpu_us']=report['samples'][-1]['cpu_us']
            if linked:
                (root/'guest.sock').unlink(missing_ok=True)
            phase[0]='restored'
            files=[root/'state',root/'memory']
            require(files[1].stat().st_size==RAM*MIB,'memory size')
            report['snapshot_bytes']=sum(f.stat().st_size for f in files)
            report['allocated_bytes']=sum(f.stat().st_blocks*512 for f in files)
            hashes=[digest(f) for f in files]
            start=time.monotonic_ns()
            with instance(scope,root,'restored',nonce,report['restored']) as guest:
                require(hashes==[digest(f) for f in files],'snapshot changed')
                load=time.monotonic_ns()
                sample()
                guest.load()
                guest.resume()
                restored=guest.wait(first)
                report['restored_tick_us']=elapsed(load)
                if linked:
                    report['restore_ping_us']=guest.ping()
                report['restore_with_verification_us']=elapsed(start)
                report['ticks']=[first,second,restored,guest.wait(restored)]
            guest.restored_ok()

        report['wait_cpu_us']=child_cost()-baseline
        report['final']=clean(scope)
        report['restored']['cpu_us']=report['final']['cpu_stat']['usage_usec']-report['cold']['cpu_us']
        require(report['final']['pids_current']==0,'unexpected surviving tasks')
        for f in files:
            f.unlink()
        report['snapshot_retained_us']=elapsed(saved)
    require(not root.exists(),'cleanup failed')
    report['files_removed']=True
    return report

if __name__=='__main__':
    if len(sys.argv) not in (2,3) or len(sys.argv)==3 and sys.argv[2]!='--vsock':
        raise SystemExit('Pass staged assets directory and optional --vsock only')
    from .account import reserve,settle
    with tempfile.TemporaryDirectory(dir='/tmp') as work:
        path=Path(work)/'meter.db'
        run=secrets.token_hex(16)
        hold=reserve(path,run)
        report=trial(Path(sys.argv[1]).resolve(),run,len(sys.argv)==3)
        invoice=settle(path,report)
        require(invoice==settle(path,report),'settlement replay changed')
        print(json.dumps(dict(report,reservation=hold,invoice=invoice)))
