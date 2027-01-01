"""HTTP acceptance against the document fetched from that same server."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
import unittest

from jsonschema import Draft202012Validator

from .__main__ import Handler, Server
from . import jobs
from .store import Problem
from .service import Service
from .store import uid
from .wire import document
from .policy import Limits


ISSUE = dict(task='job', project='project', scopes=['run', 'read', 'files', 'stop', 'fork'], ttl_s=600)
CREATE = dict(task='job', template='python-v1', budget_u=400, ttl_s=600)


class Wire(unittest.TestCase):
    def start(self, mode='simulation'):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.owner = uid()
        self.service = Service(Path(tmp.name)/'db', self.owner, clock=lambda: 1800000000, mode=mode)
        self.server = Server(self.service, statement_key=bytes(32))
        self.addCleanup(self.server.server_close)
        # Intentionally leave the Linux queue without workers to make pre-claim cancellation deterministic.
        thread = Thread(target=ThreadingHTTPServer.serve_forever, args=(self.server, .01))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.spec = json.loads(self.http('GET', '/openapi.json', {}, None, 200)[1])
        self.ops = {op['operationId']: (method.upper(), path, op)
                    for path, methods in self.spec['paths'].items() for method, op in methods.items()}
        self.assertEqual(len(self.ops), 29 if mode=='linux-dev' else 28)
        self.assertEqual('terminal' in self.ops, mode=='linux-dev')
        self.covered = set()
        self.token = self.owner
        org = dict(org='org', cap_u=3000)
        self.call('createOrganization', 200, org)
        self.call('createProject', 200, dict(org, project='project'))
        self.call('createTask', 200, dict(org, project='project', agent='agent', task='job'))
        self.issuer = uid()
        self.key = self.call('issue', 201, ISSUE, key=self.issuer)
        self.token = self.key['token']
        self.box = self.call('create', 202, CREATE)['resource']

    def http(self, method, path, headers, body, expected):
        conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            conn.request(method, path, body, headers)
            response = conn.getresponse()
            data = response.read()
            self.assertEqual(expected, response.status, (method, path, data[:120]))
            return response.headers.get_content_type(), data
        finally:
            conn.close()

    def valid(self, rule, data):
        validator = Draft202012Validator(dict(rule, components=self.spec['components']))
        return validator.is_valid(data)

    def call(self, name, status, body=None, *, key=None, token=None, query='', rev=1, **params):
        method, path, op = self.ops[name]
        params.setdefault('box', getattr(self, 'box', ''))
        if 'key_id' in params:
            params['key'] = params.pop('key_id')
        path = path.format(**params) + query
        headers = {'Authorization': 'Bearer ' + (self.token if token is None else token)}
        if method != 'GET':
            headers['Idempotency-Key'] = key or uid()
        if any(p['name'] == 'If-Match' for p in op['parameters']):
            headers['If-Match'] = f'"{rev}"'
        if body is not None:
            headers['Content-Type'] = 'application/json'
            if status < 300:
                rule = op['requestBody']['content']['application/json']['schema']
                self.assertTrue(self.valid(rule, body), name)
        mime, data = self.http(method, path, headers, None if body is None else json.dumps(body), status)
        responses = op['responses']
        if status < 300 or (name == 'grant' and status == 422):
            self.assertIn(str(status), responses)
            self.covered.add(name)
        response = responses.get(str(status), responses['default'])
        if status == 204:
            self.assertNotIn('content', response)
            self.assertEqual(data, b'')
            return
        contract = response['content'][mime]
        if mime == 'text/event-stream':
            frames = []
            for frame in data.decode().split('\n\n'):
                if frame:
                    self.assertTrue(frame.startswith('data: '))
                    frames.append(json.loads(frame[6:]))
                    self.assertTrue(self.valid(contract['x-frame-schema'], frames[-1]))
            return frames
        result = json.loads(data)
        self.assertTrue(self.valid(contract['schema'], result), name)
        if status >= 400:
            self.assertEqual(result['retryable'], status in (429, 503))
        return result

    def test_all_routes(self):
        self.start()
        self.assertEqual(self.call('system', 200)['org'], 'org')
        self.call('balance', 200)
        self.call('alerts', 200)
        self.call('sandboxes', 200)
        self.call('inspect', 200)
        self.call('tree', 200)
        self.call('samples', 200)
        self.call('usage', 200)
        self.call('write', 202, dict(path='note', text='hello'))
        self.assertEqual(self.call('readFile', 200, query='?path=note')['text'], 'hello')
        op = self.call('exec', 202, dict(argv=['cat', 'note'], timeout_s=2))
        self.assertEqual(self.call('poll', 200, op=op['id']), op)
        self.assertEqual(self.call('events', 200, op=op['id'])[0]['data'], 'hello')
        self.assertEqual(len(self.call('events', 200, op=op['id'], query='?after=1')), 1)
        self.assertEqual(self.call('cancel', 409, op=op['id'])['code'], 'ALREADY_COMPLETE')
        self.assertEqual(self.call('grant', 422, dict(port=8080), token=self.owner)['code'], 'PREVIEW_DISABLED')
        self.assertFalse(any(k.startswith('2') for k in self.ops['grant'][2]['responses']))
        child = self.call('fork', 202, CREATE)['resource']
        self.call('pause', 202)
        self.call('resume', 202, rev=2)
        self.call('receipt', 409, task='job')
        self.call('terminate', 202, box=child)
        self.call('terminate', 202)
        self.call('events', 410, op=op['id'])
        bill = self.call('receipt', 200, task='job')
        signed = self.call('statement', 200, task='job', token=self.owner)
        self.assertEqual(bill, signed['data']['receipt'])
        path_key = self.key['id']
        rotated = self.call('rotate', 201, token=self.owner, key_id=path_key)
        self.call('system', 401)
        self.call('system', 200, token=rotated['token'])
        self.call('revoke', 204, token=self.owner, key_id=rotated['id'])
        self.call('system', 401, token=rotated['token'])
        self.assertEqual(set(self.ops) - self.covered, {'cancel'})

    def test_queued_cancel(self):
        self.start('linux-dev')
        info = self.call('system', 200)
        self.assertIs(type(info['live_terminal']), bool)
        self.assertNotIn('actor', info)
        self.assertNotIn('token', info)
        ticket = self.call('exec', 202, dict(argv=['pwd'], timeout_s=1))
        self.assertEqual(ticket['status'], 'pending')
        key = uid()
        result = self.call('cancel', 202, key=key, op=ticket['id'])
        self.assertEqual((result['status'], result['error']), ('failed', 'CANCELLED'))
        self.assertEqual(result, self.call('cancel', 202, key=key, op=ticket['id']))
        self.assertEqual(result, self.call('poll', 200, op=ticket['id']))
        self.assertEqual(self.call('events', 200, op=ticket['id'])[0]['channel'], 'cancelled')
        self.call('cancel', 409, op=ticket['id'])

    def test_denials(self):
        self.start()
        self.call('createOrganization', 403, dict(org='foreign', cap_u=200))
        self.call('issue', 403, ISSUE)
        self.call('statement', 403, task='job')
        self.call('grant', 403, dict(port=8080))
        self.call('grant', 400, dict(port=80), token=self.owner)
        self.call('pause', 412, rev=2)
        self.call('pause', 400, dict(extra=True))
        self.call('readFile', 400, query='?path=a&path=b')
        self.call('events', 400, op=uid(), query='?after=-1')
        self.call('create', 422, dict(CREATE, template='node-v1'))
        self.call('create', 404, dict(CREATE, task='demo-task'))
        foreign = self.call('issue', 201, dict(ISSUE, task='demo-task', project='demo'), token=self.owner)
        self.call('inspect', 404, token=foreign['token'])
        self.call('cancel', 404, op=uid())
        lost = self.call('issue', 409, ISSUE, token=self.owner, key=self.issuer)
        self.assertEqual(lost['key_id'], self.key['id'])
        self.assertNotIn('token', lost)
        changed = self.call('issue', 409, dict(ISSUE, ttl_s=700), token=self.owner, key=self.issuer)
        self.assertEqual(changed['code'], 'CONFLICT')
        schema = self.spec['components']['schemas']['Error']
        for malformed in (dict(changed, token='leak'), dict(changed, retryable='false'), {'code':'WRONG'}):
            self.assertFalse(self.valid(schema, malformed))
        self.assertFalse(self.valid(schema, dict(changed, code='KEY_ALREADY_ISSUED')))
        self.server.unhealthy = True
        self.call('system', 503)

    def test_bad_http(self):
        self.start()
        auth = {'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json',
                'Idempotency-Key': uid()}
        for method, path, headers, data, expected in [
            ('PATCH', '/v1/system', auth, None, 405),
            ('GET', '/v1/system', auth, b'{}', 400),
            ('POST', '/v1/sandboxes', auth, b'{"task":"a","task":"b"}', 400),
            ('POST', '/v1/sandboxes', auth, b'null', 400),
            ('POST', '/v1/sandboxes', dict(auth, **{'Content-Type':'text/plain'}), b'{}', 415),
            ('POST', '/v1/sandboxes', dict(auth, **{'Content-Length':'400001'}), b'', 413),
            ('GET', '/v1/system', dict(auth, authorization='Bearer bad'), None, 400),
        ]:
            mime, data = self.http(method, path, headers, data, expected)
            self.assertEqual(mime, 'application/json')
            self.assertTrue(self.valid(self.spec['components']['schemas']['Error'], json.loads(data)))
        self.assertEqual(len(self.call('sandboxes', 200)['items']), 1)

    def test_statement_bindings(self):
        from .wire import matches
        from uuid import uuid4
        profile = SimpleNamespace(mode='firecracker-dev',linux=False,limits=Limits(),hold=140)
        schemas = document(profile)['components']['schemas']
        data = schemas['Statement']['properties']['data']
        self.assertIn('vm_bindings',data['required'])
        rule = data['properties']['vm_bindings']
        row = dict(epoch=uid(),boot=str(uuid4()))
        for value,expected in (({uid():row},True),({'box':row},False),({uid():dict(row,secret='x')},False),
                               ({uid():dict(row,epoch=1)},False),({uid():dict(row,boot='')},False)):
            self.assertEqual(matches(schemas,rule,value),expected)
            self.assertEqual(Draft202012Validator(rule).is_valid(value),expected)

    def test_bad_backend_output(self):
        from unittest.mock import patch
        self.start()
        for value in [dict(secret='hidden'), dict(retryable=True), None]:
            with patch.object(self.service, 'read', return_value=value):
                error = self.call('system', 503)
                self.assertEqual(error['code'], 'INVALID_RESPONSE')
                self.assertNotIn('secret', error)
        with patch.object(self.service, 'read', side_effect=Problem(403, 'SCOPE', token='secret')):
            self.assertEqual(self.call('system', 503)['code'], 'INVALID_RESPONSE')
        with patch.object(self.service, 'read', return_value=[dict(seq=1, channel='stdout')]):
            self.assertEqual(self.call('events', 503, op=uid())['code'], 'INVALID_RESPONSE')

    def test_input_bounds(self):
        self.start()
        self.call('system', 400, query='?unknown=')
        self.call('system', 400, query='?foo=&foo=')
        self.call('events', 400, op=uid(), query='?after=')
        self.call('events', 400, op=uid(), query='?after=1&after=')
        self.call('create', 400, dict(CREATE, budget_u=True))
        self.call('exec', 400, dict(argv=['pwd'], timeout_s=0))
        self.call('exec', 400, dict(argv=['pwd'], timeout_s=1, extra=True))
        self.call('create', 400, CREATE, key='key with spaces')
        self.call('create', 400)
        self.call('write', 422, dict(path='../other', text='denied'))
        self.call('events', 400, op=uid(), query='?after=9007199254740992')
        self.assertEqual(self.call('tree', 200)['files'], [])
        self.assertEqual(len(self.call('sandboxes', 200)['items']), 1)

    def test_profiles(self):
        for backend in ('simulation', 'linux-fixture', 'linux-dev', 'firecracker-dev'):
            profile = SimpleNamespace(mode=backend, linux=False, limits=Limits(), hold=140)
            self.spec = document(profile)
            schemas = self.spec['components']['schemas']
            for schema in schemas.values():
                Draft202012Validator.check_schema(schema)
            vm = backend == 'firecracker-dev'
            self.assertEqual(vm, 'measured_u' in schemas['Usage']['properties'])
            self.assertEqual(vm, self.valid({'$ref':'#/components/schemas/Create'},
                                            dict(CREATE, template='summary-v1')))
            self.assertNotIn('Preview', schemas)
            self.assertEqual(vm, 'QUARANTINE' in schemas['Box']['properties']['state']['enum'])
            self.assertEqual(vm, 'meter' in schemas['Statement']['properties']['data']['required'])


class Interrupted(Handler):
    """Damage only the outbound transport, after the real mutation has committed."""
    def handle_api(self):
        if self.path.endswith('/commands') or self.path == '/v1/keys':
            key = self.headers['Idempotency-Key'], self.headers['If-Match']
            try:
                status, payload, mime = super().handle_api()
            except Problem as exc:
                self.server.attempts.append((*key, exc.status, None))
                raise
            self.server.attempts.append((*key, status, json.loads(payload)['id']))
            if len(self.server.attempts) == 1:
                self.truncate = True
                return status, payload[:1], mime
            return status, payload, mime
        return super().handle_api()

    def send_header(self, name, value):
        if name == 'Content-Length' and getattr(self, 'truncate', False):
            value = '100'
        super().send_header(name, value)

    def stream(self, *args):
        try:
            yield from super().stream(*args)
        finally:
            self.server.closed.set()


class Transport(unittest.TestCase):
    start = Wire.start
    http = Wire.http
    valid = Wire.valid
    call = Wire.call

    def setUp(self):
        from clients.vander import Client
        self.start('linux-dev')
        self.server.RequestHandlerClass = Interrupted
        self.server.closed = Event()
        self.server.attempts = []
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.client = Client(self.token, self.url, deadline_ms=500)
        self.env = dict(os.environ, VANDER_KEY=self.token, VANDER_URL=self.url,
                        VANDER_BOX=self.box, VANDER_DEADLINE_MS='500')

    def test_poll_deadline(self):
        ticket = self.client.start(self.box, ['pwd'])
        started = time.monotonic()
        with self.assertRaisesRegex(TimeoutError, 'deadline|Poll'):
            self.client.wait(ticket, timeout_s=.12, poll_s=1)
        self.assertLess(time.monotonic() - started, .45)
        self.assertEqual(self.client.poll(ticket['id']), ticket)
        self.client.cancel(ticket['id'])

    def test_lost_secret(self):
        from clients.vander import APIError, Client
        owner = Client(self.owner, self.url)
        key = uid()
        with self.assertRaises(APIError) as exc:
            owner.issue(**ISSUE, key=key)
        self.assertEqual(exc.exception.code, 'KEY_ALREADY_ISSUED')
        self.assertEqual(exc.exception.key_id, self.server.attempts[0][3])
        self.assertEqual(self.server.attempts[1], (key, None, 409, None))
        owner.revoke(exc.exception.key_id)

    def exercise(self, kind, action, op=None, after=0):
        if kind == 'python':
            if action == 'start':
                return self.client.start(self.box, ['pwd'])
            if action == 'cancel':
                return self.client.cancel(op)
            if not after:
                stream = self.client.events(op)
                first = next(stream)
                with self.assertRaisesRegex(TimeoutError, 'deadline.*after=1'):
                    next(stream)
                return [first]
            return list(self.client.events(op, after))
        if kind == 'typescript':
            cmd = ['node', '--experimental-strip-types', '--input-type=module', '-e', """
                import {Client} from './clients/vander.ts'
                const env=process.env
                const c=new Client(env.VANDER_KEY,env.VANDER_URL,Number(env.VANDER_DEADLINE_MS))
                const [,action,op,after]=process.argv
                if(action==='start')console.log(JSON.stringify(await c.start(env.VANDER_BOX,['pwd'])))
                else if(action==='cancel')console.log(JSON.stringify(await c.cancel(op)))
                else{
                  const frames=[]
                  try{
                    for await(const frame of c.events(op,Number(after)))frames.push(frame)
                    if(after==='0')throw new Error('missing deadline')
                  }catch(err){
                    if(after!=='0'||!/Stream deadline.*after=1/.test(err.message))throw err
                  }
                  console.log(JSON.stringify(frames))
                }
                """, action, op or '', str(after)]
            return json.loads(subprocess.check_output(cmd, env=self.env, timeout=8))
        timed = action == 'events' and not after
        if kind == 'cli':
            args = ['start', self.box, 'pwd'] if action == 'start' else [action, op]
            if action == 'events':
                args.extend(['--after', str(after)])
            child = subprocess.run([sys.executable, '-B', 'clients/vander.py', *args],
                                   env=self.env, capture_output=True, timeout=8)
            self.assertEqual(child.returncode, (124 if timed else 130) if action == 'events' else 0,
                             child.stderr)
            if timed:
                self.assertEqual(json.loads(child.stderr)['code'], 'DEADLINE')
                self.assertIn(b'after=1', child.stderr)
            value = json.loads(child.stdout)
            return [value] if action == 'events' else value
        args = dict(command='pwd') if action == 'start' else dict(operation=op)
        if action == 'events':
            args.update(after=after)
        request = dict(jsonrpc='2.0', id=1, method='tools/call', params=dict(
            name=action, arguments=args, _meta=dict(progressToken='wire')))
        raw = subprocess.check_output([sys.executable, '-B', 'clients/mcp_stdio.py'], env=self.env,
                                      input=(json.dumps(request)+'\n').encode(), timeout=8)
        *progress, reply = map(json.loads, raw.splitlines())
        value = json.loads(reply['result']['content'][0]['text'])
        if timed:
            self.assertTrue(reply['result']['isError'])
            self.assertEqual(value['code'], 'DEADLINE')
            self.assertIn('after=1', value['error'])
            self.assertEqual(value['partial'], [json.loads(event['params']['message']) for event in progress])
            return value['partial']
        return value

    def test_lost_ack_and_stream_deadline(self):
        for kind in ('python', 'typescript', 'cli', 'mcp'):
            with self.subTest(client=kind):
                self.server.attempts.clear()
                self.server.closed.clear()
                op = self.exercise(kind, 'start')['id']
                first, second = self.server.attempts
                self.assertEqual(first, second)
                self.assertEqual(first[1:], ('"1"', 202, op))
                with self.service.tx() as db:
                    self.assertEqual(db.execute("SELECT count(*) n FROM jobs WHERE state='queued'").fetchone()['n'], 1)
                    jobs.append(db, op, 'stdout', 'partial')
                started = time.monotonic()
                frames = self.exercise(kind, 'events', op)
                self.assertGreaterEqual(time.monotonic() - started, .45)
                self.assertLess(time.monotonic() - started, 4)
                self.assertEqual([(f['seq'], f['data']) for f in frames], [(1, 'partial')])
                self.assertTrue(self.server.closed.wait(1), 'server still tailing disconnected stream')
                self.assertEqual(self.client.poll(op)['status'], 'pending')
                result = self.exercise(kind, 'cancel', op)
                self.assertEqual(result['error'], 'CANCELLED')
                self.assertEqual(self.client.poll(op), result)
                resumed = self.exercise(kind, 'events', op, after=1)
                self.assertEqual([(f['seq'], f['channel']) for f in resumed], [(2, 'cancelled')])
