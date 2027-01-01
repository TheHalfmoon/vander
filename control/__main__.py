"""Loopback engineering server. Optional fixed Linux fixture."""
import argparse
import json
import os
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qsl
from .store import BASE,Problem,need
from .service import Service

FILES={'/':('web/index.html','text/html'),'/web/style.css':('web/style.css','text/css'),
       '/web/app.js':('web/app.js','application/javascript'),'/openapi.json':('docs/vander/api.json','application/json')}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def handle_api(self):
        host='127.0.0.1:'+str(self.server.server_port)
        need(self.headers.get('Host')==host,403,'HOST')
        need(self.headers.get('Origin','http://'+host)=='http://'+host,403,'ORIGIN')
        u=urlsplit(self.path)
        if u.path in FILES and self.command=='GET':
            file,mime=FILES[u.path]
            return 200,(BASE.parent/file).read_bytes(),mime
        self.server.admit()
        auth=self.headers.get('Authorization','')
        need(auth.startswith('Bearer '),401,'AUTH')
        size=int(self.headers.get('Content-Length','0'))
        need(0<=size<=400000 and 'Transfer-Encoding' not in self.headers,413,'SIZE')
        data=json.loads(self.rfile.read(size).decode('utf8')) if size else {}
        status,out=self.server.service.request(self.command,u.path,auth[7:],data,
            self.headers.get('Idempotency-Key',''),self.headers.get('If-Match',''),
            dict(parse_qsl(u.query,max_num_fields=10)))
        if u.path.endswith('/events'):
            return status,''.join('data: '+json.dumps(x)+'\n\n' for x in out).encode(),'text/event-stream'
        return status,b'' if status==204 else json.dumps(out).encode(),'application/json'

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
            status,payload,mime=err.status,json.dumps(err.body).encode(),'application/json'
        self.send_response(status)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(payload)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(payload)

    do_GET=do_POST=do_DELETE=do_PUT=dispatch

class Server(ThreadingHTTPServer):
    def __init__(self,service,port=0):
        self.service=service
        self.slots=threading.BoundedSemaphore(24)
        self.times=deque()
        self.lock=threading.Lock()
        self.last=0
        super().__init__(('127.0.0.1',port),Handler)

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
        with self.lock:
            now=time.monotonic()
            while self.times and self.times[0]<now-60:
                self.times.popleft()
            need(len(self.times)<600,429,'RATE_LIMIT')
            self.times.append(now)

    def service_actions(self):
        if time.monotonic()-self.last>5:
            self.service.sweep()
            self.last=time.monotonic()

if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument('--port',type=int,default=8787)
    p.add_argument('--db',default=os.getenv('VANDER_DB'))
    p.add_argument('--prices',type=argparse.FileType('r',encoding='utf8'))
    p.add_argument('--cap',type=int,default=1000000)
    p.add_argument('--linux-fixture',action='store_true')
    args=p.parse_args()
    if not args.db:
        p.error('Set --db to a private database path outside the checkout')
    service=Service(args.db,os.environ.get('VANDER_OWNER',''),args.cap,json.load(args.prices) if args.prices else None)
    if args.linux_fixture:
        from .linux import run
        run('check')
        service.linux=True
    with Server(service,args.port) as server:
        print('Vander simulation listening on http://127.0.0.1:'+str(server.server_port),flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
