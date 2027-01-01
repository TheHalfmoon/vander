"""HTTP acceptance against the document fetched from that same server."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest

from jsonschema import Draft202012Validator

from .__main__ import Server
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
        self.assertEqual(len(self.ops), 28)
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
