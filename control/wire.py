"""Backend-specific OpenAPI 3.1 contract for the local /v1 server."""
import json
import re
import secrets
from urllib.parse import parse_qsl
from .store import BASE, need, validate

TEXT = dict(type='string')
UINT = dict(type='integer', minimum=0)
IDENTIFIER = dict(type='string', pattern='^[0-9a-f]{32}$')
NAME = dict(type='string', pattern='^[a-z0-9-]{1,48}$')


def obj(**props):
    return dict(type='object', properties=props, required=list(props), additionalProperties=False)


def array(item):
    return dict(type='array', items=item)


def ref(name):
    return {'$ref': '#/components/schemas/' + name}


def content(schema):
    return {'application/json': {'schema': schema}}


def reply(description, schema):
    return dict(description=description, content=content(schema))


def document(service):
    spec = json.loads((BASE.parent/'docs/vander/api.json').read_text('utf8'))
    vm = service.mode == 'firecracker-dev'
    backend = 'linux-fixture' if service.linux else service.mode
    spec['info'] = dict(title='Vander loopback API', version='1.1.0',
                        description=f'{backend}. Use JSON up to 400000 bytes. Replay the identical mutation '
                        'with its original key and revision on ambiguous failure. Poll accepted operations '
                        'until terminal. A 202 can include an already failed or completed operation.')
    spec['components']['securitySchemes']['ownerSession']['description'] = (
        'Local operator bearer secret. This fixture has no MFA or remote session provider.')
    schemas = spec['components']['schemas']
    paths = spec['paths']
    del schemas['Preview']
    schemas['Error']['properties']['code']['not'] = dict(const='KEY_ALREADY_ISSUED')
    schemas['Error']['properties']['request_id'] = IDENTIFIER
    schemas['DuplicateKey']['properties'].update(key_id=IDENTIFIER, request_id=IDENTIFIER)
    templates = ['python-v1', 'summary-v1'] if vm else ['python-v1']
    schemas['Create']['properties']['template']['enum'] = templates
    schemas['Create']['properties']['budget_u']['minimum'] = max(140, service.hold)
    schemas['Create']['properties']['budget_u']['description'] = 'Sandbox ceiling in micro-USD within task cap.'
    schemas['File']['properties']['path'].update(maxLength=240, description='Relative ASCII segments, no . or ..')
    schemas['File']['properties']['text']['description'] = 'Up to 65536 UTF-8 bytes.'
    schemas['Box']['properties']['state']['enum'] = (['STARTING', 'QUARANTINE'] if vm else []) + [
        'READY', 'PAUSED', 'STOPPING', 'TERMINATED']
    limits = {k: UINT for k in vars(service.limits)}
    if vm:
        limits.update(template=TEXT, minimum_u=UINT, max_lifetime_s=UINT)
        schemas['Usage']['properties']['measured_u'] = UINT
    schemas.update(
        System=obj(project=TEXT, agent=TEXT, org=TEXT, mode=dict(const=backend),
                   task=TEXT, scopes=array(TEXT), **limits),
        Balance=obj(cap_u=UINT, held_u=UINT, spent_u=UINT, available_u=UINT),
        Alerts=obj(items=array(obj(id=TEXT, happened=UINT, action=TEXT))),
        Sandboxes=obj(items=array(ref('Box'))),
        Tree=obj(files=array(obj(path=TEXT, bytes=UINT))),
        Sample=obj(id=TEXT, cpu_us=UINT, wall_us=UINT, peak_kib=UINT, stored_bytes=UINT,
                   exit_code=dict(type='integer')),
        CatalogEntry=obj(id=NAME, cap_u=UINT))
    sample = obj(id=TEXT, cpu_us=UINT, wall_us=UINT, peak_kib=UINT,
                 stored_bytes=UINT, phase=TEXT, pids=UINT) if vm else ref('Sample')
    schemas['Samples'] = obj(items=array(sample))
    meter = {}
    if vm:
        meter['meter'] = array(obj(box=TEXT, n=UINT, action=TEXT, cpu=UINT, elapsed=UINT,
                                   ram=UINT, storage=UINT, size=UINT, peak=UINT, pids=UINT))
    schemas['Statement'] = obj(mac=dict(type='string', pattern='^[0-9a-f]{64}$'), data=obj(
        backend=dict(const=service.mode), receipt=ref('Receipt'), samples=array(ref('Sample')),
        caps=dict(type='object', additionalProperties=UINT),
        entries=array(obj(id=TEXT, box=TEXT, day=TEXT, cpu=UINT, ram=UINT,
                          debit=dict(type='integer'), reason=TEXT)),
        credits=array(obj(reversal=TEXT, original=TEXT, amount=UINT)), **meter))

    def add(route, name, result, scope='read', body=None, method='get', status='200'):
        params = [dict(name=k, required=True, schema=NAME if k == 'task' else TEXT, **{'in': 'path'})
                  for k in re.findall(r'{(\w+)}', route)]
        if method == 'post':
            params.append(dict(name='Idempotency-Key', required=True, schema=dict(type='string'),
                               **{'in': 'header'}))
        op = dict(operationId=name, parameters=params, responses={status: reply('Success', ref(result))})
        op['x-scope'] = scope
        if body:
            op['requestBody'] = dict(required=True, content=content(ref(body)))
        paths.setdefault('/v1/' + route, {})[method] = op

    for route in ('system', 'balance', 'alerts', 'sandboxes'):
        add(route, route, route.title())
    add('sandboxes/{box}/tree', 'tree', 'Tree', 'files')
    add('sandboxes/{box}/samples', 'samples', 'Samples')
    add('tasks/{task}/statement', 'statement', 'Statement', 'owner')
    add('keys/{key}/rotate', 'rotate', 'NewKey', 'owner', method='post', status='201')
    for route, fields in [('organizations', ['org']), ('projects', ['org', 'project']),
                          ('tasks', ['org', 'project', 'task', 'agent'])]:
        name = 'Create' + route[:-1].title()
        schemas[name] = obj(cap_u=dict(type='integer', minimum=service.hold, maximum=10**12),
                            **dict.fromkeys(fields, NAME))
        add(route, 'create' + route[:-1].title(), 'CatalogEntry', 'owner', name, 'post')

    operations = {op['operationId']: op for path in paths.values() for op in path.values()}
    for op in operations.values():
        op['responses']['default'] = reply('Request rejected. Retry only retryable failures with the '
                                           'same idempotency key and original payload.', ref('Error'))
        if op['x-scope'] == 'owner':
            op['security'] = [{'ownerSession': []}]
        for p in op['parameters']:
            if p['in'] == 'path':
                p['schema'] = NAME if p['name'] == 'task' else IDENTIFIER
            elif p['name'] == 'Idempotency-Key':
                p['schema'].update(minLength=1, maxLength=128)
            elif p['name'] == 'If-Match':
                p['schema']['pattern'] = '^"[0-9]+"$'
    for name in ('issue', 'rotate'):
        operations[name]['summary'] = 'Issue a one-time task key' if name == 'issue' else 'Revoke and replace a task key'
        operations[name]['responses']['409'] = reply('Changed request or credential already returned',
                                                     dict(oneOf=[ref('Error'), ref('DuplicateKey')]))
    operations['revoke']['summary'] = 'Revoke a task key'
    operations['grant'].update(summary='Disabled. No viewer URL or grant is issued.')
    del operations['grant']['responses']['201']
    operations['grant']['responses']['422'] = reply('PREVIEW_DISABLED', dict(
        allOf=[ref('Error'), dict(properties=dict(code=dict(const='PREVIEW_DISABLED')))]))
    operations['cancel']['description'] = (
        'Requires stop. Queued work can fail immediately with CANCELLED. For pending work poll until '
        'terminal. Replay returns the original response. Completed work returns 409.')
    operations['cancel']['responses']['409'] = reply('Already complete, state or key conflict', ref('Error'))
    operations['events']['x-scope'] = 'read run files'
    operations['events']['summary'] = 'Stream frames with read, run and files scopes'
    operations['events']['parameters'][-1].update(required=False, schema=dict(UINT, default=0))
    operations['events']['responses']['200']['content']['text/event-stream'] = {
        'schema': dict(type='string', description='One JSON Frame per data line followed by a blank line.'),
        'x-frame-schema': ref('Frame')}
    operations['exec']['description'] = ('Requires run and files. Only supported guest programs are admitted.'
                                         if vm or backend == 'linux-dev' else
                                         'Requires run. File consumers also require files.')
    if backend in ('linux-dev', 'firecracker-dev'):
        operations['exec'].update(summary='Run an allowed command', **{'x-scope': 'run files'})
    if vm:
        operations['fork']['x-scope'] = 'run files fork'
        operations['fork']['summary'] = 'Fork a paused sandbox'
    return spec


def routes(spec):
    """Compile the published path and method set once at startup."""
    def parameter(match):
        rule = NAME if match[1] == 'task' else IDENTIFIER
        return rule['pattern'][1:-1]

    return [(re.compile(re.sub(r'{(\w+)}', parameter, path)), methods)
            for path, methods in spec['paths'].items()]


def unique_fields(pairs):
    fields = dict(pairs)
    need(len(fields) == len(pairs))
    return fields


def parse_request(handler, url):
    methods = next((m for pattern, m in handler.server.routes if pattern.fullmatch(url.path)), None)
    need(methods, 404, 'NOT_FOUND')
    operation = methods.get(handler.command.lower())
    need(operation, 405, 'METHOD')
    query = unique_fields(parse_qsl(url.query, max_num_fields=10, strict_parsing=True, errors='strict'))
    params = {p['name']: p for p in operation['parameters'] if p['in'] == 'query'}
    need(query.keys() <= params.keys() and all(query.get(k) for k, p in params.items() if p['required']))
    if 'after' in query:
        need(re.fullmatch('[0-9]+', query['after']))
    length = handler.headers.get('Content-Length', '0')
    need(re.fullmatch('[0-9]+', length))
    size = int(length)
    need(size <= 400000 and 'Transfer-Encoding' not in handler.headers, 413, 'SIZE')
    data = {}
    if size:
        need(handler.headers.get_content_type() == 'application/json', 415, 'MEDIA_TYPE')
        payload = handler.rfile.read(size)
        need(len(payload) == size)
        data = json.loads(payload.decode('utf8'), object_pairs_hook=unique_fields)
        need(type(data) is dict and 'requestBody' in operation)
    if operation['operationId'] == 'grant':
        need(secrets.compare_digest(handler.headers['Authorization'][7:], handler.server.service.owner),
             403, 'SCOPE')
        validate(data, 'Grant')
        need(re.fullmatch('"[0-9]+"', handler.headers.get('If-Match', '')), 412, 'REVISION')
    return data, query
