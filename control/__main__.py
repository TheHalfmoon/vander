"""Loopback engineering server. Optional fixed Linux fixture."""
import argparse
import select
import re
import secrets
import json
import os
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qsl
from .store import BASE,Problem,need
from .service import Service
from . import wire

FILES={'/overview':('web/overview.html','text/html'),'/overview.js':('web/overview.js','application/javascript'),
       '/overview.css':('web/overview.css','text/css'), '/':('web/index.html','text/html'),'/web/style.css':('web/style.css','text/css'),
       '/web/app.js':('web/app.js','application/javascript')}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def handle_api(self):
        for name in ('Host','Origin','Authorization','Content-Length','Content-Type','Idempotency-Key','If-Match'):
            need(len(self.headers.get_all(name,[]))<=1)
        host='127.0.0.1:'+str(self.server.server_port)
        need(self.headers.get('Host')==host,403,'HOST')
        need(self.headers.get('Origin','http://'+host)=='http://'+host,403,'ORIGIN')
        u=urlsplit(self.path)
        if u.path=='/openapi.json' and self.command=='GET':
            return 200,self.server.openapi,'application/json'
        if u.path in FILES and self.command=='GET':
            file,mime=FILES[u.path]
            return 200,(BASE.parent/file).read_bytes(),mime
        self.server.admit()
        auth=self.headers.get('Authorization','')
        need(auth.startswith('Bearer ') and auth[7:] and auth.isascii(),401,'AUTH')
        data,query=wire.parse_request(self,u)
        statement=re.fullmatch(r'/v1/tasks/([a-z0-9-]{1,48})/statement',u.path)
        if statement:
            from .evidence import export
            service=self.server.service
            need(secrets.compare_digest(auth[7:],service.owner),403,'SCOPE')
            result=export(service,statement[1],self.server.statement_key)
            wire.check_response(self,200,result)
            return 200,json.dumps(result).encode(),'application/json'
        status,out=self.server.service.request(self.command,u.path,auth[7:],data,
            self.headers.get('Idempotency-Key',''),self.headers.get('If-Match',''),
            query)
        wire.check_response(self,status,out)
        if u.path.endswith('/events') and self.server.service.mode in ('linux-dev','firecracker-dev'):
            return status,self.stream(u,auth[7:],out),'text/event-stream'
        if u.path.endswith('/events'):
            return status,''.join('data: '+json.dumps(x)+'\n\n' for x in out).encode(),'text/event-stream'
        return status,b'' if status==204 else json.dumps(out).encode(),'application/json'

    def stream(self,u,token,frames):
        cursor=int(dict(parse_qsl(u.query)).get('after',0))
        deadline=time.monotonic()+self.server.service.limits.queue_seconds+self.server.service.limits.seconds+4
        while time.monotonic()<deadline:
            wire.check_response(self,200,frames)
            for frame in frames:
                yield ('data: '+json.dumps(frame)+'\n\n').encode()
                cursor=frame['seq']
                if frame['channel'] in ('exit','timeout','cancelled'):
                    return
            if not frames:
                _,op=self.server.service.request('GET',u.path[:-7],token)
                if op['status']!='pending':
                    _,frames=self.server.service.request('GET',u.path,token,query={'after':cursor})
                    if not frames:
                        return
                    continue
            # No HTTP pipelining. Stop tailing as soon as the reader disconnects.
            # Transport closure never constitutes authorization to cancel a job.
            if select.select([self.connection],[],[],.04)[0]:
                return
            _,frames=self.server.service.request('GET',u.path,token,query={'after':cursor})

    def dispatch(self):
        try:
            status,payload,mime=self.handle_api()
        except Exception as exc:
            if isinstance(exc,Problem):
                err=exc
            elif isinstance(exc,(UnicodeError,ValueError,RecursionError)):
                err=Problem(400,'INVALID')
            else:
                err=Problem(503,'UNAVAILABLE')
            try:
                wire.check_response(self,err.status,err.body)
            except Problem as invalid:
                err=invalid
            status,payload,mime=err.status,json.dumps(err.body).encode(),'application/json'
        self.send_response(status)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        if isinstance(payload,bytes):
            self.send_header('Content-Length',str(len(payload)))
        else:
            self.send_header('Connection','close')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        self.end_headers()
        try:
            for chunk in ([payload] if isinstance(payload,bytes) else payload):
                self.wfile.write(chunk)
                self.wfile.flush()
        except (OSError,Problem):
            self.close_connection=True

    do_GET=do_POST=do_DELETE=do_PUT=do_PATCH=do_OPTIONS=dispatch

class Server(ThreadingHTTPServer):
    def __init__(self,service,port=0,*,statement_key=None):
        if statement_key is not None:
            need(type(statement_key) is bytes and len(statement_key)==32,400,'SIGNING_KEY')
        self.statement_key=statement_key
        self.service=service
        spec=wire.document(service)
        self.openapi=json.dumps(spec,separators=(',',':')).encode()
        self.schemas=spec['components']['schemas']
        self.routes=wire.routes(spec)
        self.slots=threading.BoundedSemaphore(24)
        self.times=deque()
        self.lock=threading.Lock()
        self.unhealthy=False
        self.last=0
        super().__init__(('127.0.0.1',port),Handler)

    def serve_forever(self,poll_interval=.1):
        from .jobs import Worker
        workers=[]
        if self.service.mode=='linux-dev' and not getattr(self.service,'external_workers',False):
            workers=[Worker(self.service) for _ in range(self.service.limits.workers)]
        for worker in workers:
            worker.start()
        try:
            super().serve_forever(poll_interval)
        finally:
            for worker in workers:
                worker.done.set()
            for worker in workers:
                worker.join()

    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self,request,address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.slots.release()

    def get_request(self):
        sock,addr=super().get_request()
        sock.settimeout(5)
        return sock,addr

    def admit(self):
        need(not self.unhealthy,503,'RECONCILIATION_UNAVAILABLE')
        with self.lock:
            now=time.monotonic()
            while self.times and self.times[0]<now-60:
                self.times.popleft()
            need(len(self.times)<600,429,'RATE_LIMIT')
            self.times.append(now)

    def service_actions(self):
        if time.monotonic()-self.last>5:
            try:
                self.service.sweep()
            except Exception:
                # Keep retrying reconciliation without exposing database details.
                self.unhealthy=True
            else:
                self.unhealthy=False
            finally:
                self.last=time.monotonic()

if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument('--port',type=int,default=8787)
    p.add_argument('--db',default=os.getenv('VANDER_DB'))
    p.add_argument('--prices',type=argparse.FileType('r',encoding='utf8'))
    p.add_argument('--cap',type=int,default=1000000)
    p.add_argument('--linux-fixture',action='store_true')
    p.add_argument('--backend',choices=['simulation','linux-dev','firecracker-dev'],default='simulation')
    p.add_argument('--assets',help='Verified guest assets directory for firecracker-dev')
    p.add_argument('--provisioned',action='store_true')
    p.add_argument('--hosted',action='store_true',help='Require enrolled hosted identity on provisioned PG18')
    p.add_argument('--wake-on-command',action='store_true')
    p.add_argument('--renewable-grants',action='store_true',help='Dedicated SQLite or provisioned PG18 test-prepaid worker')
    p.add_argument('--custody',nargs=3,metavar=('KEY_DIR','WITNESS_DIR','IDENTITY'),
                   help='Use an enrolled split-custody persistent-sleep cell')
    p.add_argument('--persistent-sleep',action='store_true',help='Dedicated Firecracker VM cell with encrypted restart snapshots')
    p.add_argument('--vm-idle',type=int,choices=range(2,41),metavar='2..40',
                   help='Seconds before an idle trusted VM sleeps and wakes on command')
    p.add_argument('--tenant-schema',choices=('expanded','previous'),
                   help='Check exact PG18 schema and login privileges before serving')
    pg=p.add_mutually_exclusive_group()
    pg.add_argument('--reuse-postgres',action='store_true')
    pg.add_argument('--pool-size',type=int)
    from .policy import Limits
    for name,value in vars(Limits()).items():
        p.add_argument('--'+name,type=int,default=value)
    args=p.parse_args()
    limits=Limits(args.workers,args.slots,args.seconds,args.retention)
    if not args.db:
        p.error('Set --db to a private database path outside the checkout')
    if args.hosted and args.tenant_schema!='expanded':
        p.error('--hosted requires --tenant-schema expanded and --provisioned')
    if args.tenant_schema:
        if not args.provisioned or not args.db.startswith(('postgresql:','postgres:')):
            p.error('--tenant-schema requires --provisioned and a dedicated PostgreSQL database')
        from .migration import preflight
        preflight(args.db,previous=args.tenant_schema=='previous')
    if args.linux_fixture and args.backend!='simulation':
        p.error('Choose one backend')
    if args.backend=='linux-dev':
        from runner.worker import run
        if run(['pwd'],{},2,lambda *_:None)['exit_code']!=0:
            p.error('Linux preflight failed')
    from .reuse import SerialPostgres
    from .pool import PooledPostgres
    factory=PooledPostgres if args.pool_size is not None else SerialPostgres if args.reuse_postgres else Service
    extra={}
    if args.renewable_grants:
        if (args.backend not in ('simulation','linux-dev') or args.linux_fixture or args.wake_on_command
                or args.pool_size is not None or args.reuse_postgres or args.hosted):
            p.error('Renewable grants require a dedicated worker profile')
        if args.db.startswith(('postgres:', 'postgresql:')):
            if not args.provisioned or args.tenant_schema != 'expanded' or args.backend != 'linux-dev':
                p.error('PG grants require --backend linux-dev --provisioned --tenant-schema expanded')
            from .pg_grants import PgRenewableService
            factory=PgRenewableService
        else:
            if args.provisioned:
                p.error('SQLite grants require bootstrap')
            from .grants import RenewableService
            factory=RenewableService
    if (args.custody or 'VANDER_CUSTODY_HEAD' in os.environ) and not (args.persistent_sleep and args.custody):
        p.error('A custody head requires --custody and --persistent-sleep')
    if args.persistent_sleep and (args.backend!='firecracker-dev' or args.vm_idle is None):
        p.error('--persistent-sleep requires firecracker-dev and --vm-idle')
    if args.vm_idle is not None and args.backend!='firecracker-dev':
        p.error('--vm-idle requires firecracker-dev')
    if args.backend=='firecracker-dev':
        if not args.assets or args.provisioned or args.pool_size or args.reuse_postgres or args.wake_on_command:
            p.error('Firecracker development requires --assets, dedicated SQLite and --vm-idle for automatic wake')
        from .microvm import MicroVM
        factory=MicroVM
        if args.persistent_sleep:
            from .sleep import DurableVM
            factory=DurableVM
        extra={'assets':args.assets}
        if args.custody:
            extra['custody']=(*args.custody,os.environ.pop('VANDER_CUSTODY_HEAD',None))
    service=factory(args.db,os.environ.get('VANDER_OWNER',''),args.cap,json.load(args.prices) if args.prices else None,
                    mode='linux-fixture' if args.linux_fixture else args.backend,bootstrap=not args.provisioned,limits=limits,**extra,
                    **({'pool_size':args.pool_size} if args.pool_size is not None else {}))
    if args.backend=='linux-dev' and args.db.startswith(('postgresql:','postgres:')):
        with service.tx() as db:
            service.external_workers=db.execute("SELECT to_regnamespace('dispatch') IS NOT NULL AS scoped").fetchone()['scoped']
        if service.external_workers and args.tenant_schema!='expanded':
            p.error('External scoped workers require expanded provisioned PG18')
    if args.hosted:
        from .owners import require_hosted
        require_hosted(service)
    service.auto_wake=args.wake_on_command or args.vm_idle is not None
    if args.vm_idle is not None:
        service.idle=args.vm_idle
    if args.linux_fixture:
        from .linux import run
        run('check')
        service.linux=True
    signing=os.environ.pop('VANDER_STATEMENT_HEX',None)
    with Server(service,args.port,statement_key=bytes.fromhex(signing) if signing is not None else None) as server:
        print('Vander '+service.mode+' listening on http://127.0.0.1:'+str(server.server_port),flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if hasattr(service,'close'):
                service.close()
