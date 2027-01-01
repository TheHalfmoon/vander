"""Backend-specific OpenAPI 3.1 contract for the local /v1 server."""
import json
import re
import secrets
from urllib.parse import parse_qsl
from .store import BASE, Problem, need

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
    spec['info'] = dict(title='Vander loopback API', version='1.2.0',
                        description=f'{backend}. Use JSON up to 400000 bytes. Replay the identical mutation '
                        'with its original key and revision on ambiguous failure. Poll accepted operations '
                        'until terminal. A 202 can include an already failed or completed operation.')
    spec['components']['securitySchemes']['ownerSession']['description'] = (
        'Local operator bearer secret. This fixture has no MFA or remote session provider.')
    schemas = spec['components']['schemas']
    paths = spec['paths']
    if getattr(service, 'renewable_grants', False):
        from copy import deepcopy
        renew = deepcopy(paths['/v1/sandboxes/{box}/resume'])
        renew['post'].update(operationId='renew', summary='Renew your active execution grant',
                             description='Use the current revision. Read the new revision after renewal or settlement.')
        paths['/v1/sandboxes/{box}/renew'] = renew
        for endpoint, scopes in [('pause', 'run stop'), ('fork', 'run fork')]:
            paths['/v1/sandboxes/{box}/'+endpoint]['post']['x-scope'] = scopes
        spec['info']['description'] += ' Renewable grants advance the revision after each settlement.'
    del schemas['Preview']
    schemas['Error']['properties']['code']['not'] = dict(const='KEY_ALREADY_ISSUED')
    schemas['Error']['properties']['request_id'] = IDENTIFIER
    schemas['DuplicateKey']['properties'].update(key_id=IDENTIFIER, request_id=IDENTIFIER)
    for name in ('Box', 'Operation', 'NewKey'):
        schemas[name]['properties']['id'] = IDENTIFIER
    schemas['Operation']['properties']['resource'] = IDENTIFIER
    schemas['Frame']['properties']['seq'].update(minimum=1, maximum=2**53-1)
    schemas['Frame']['oneOf'] = [
        dict(properties=dict(channel=dict(const='exit'), exit_code=dict(type='integer'))),
        dict(properties=dict(channel={'not': dict(const='exit')}))]
    for name in ('IssueKey', 'Create'):
        schemas[name]['properties']['task'].update(NAME)
    schemas['IssueKey']['properties']['project'].update(NAME)
    schemas['Exec']['properties']['argv']['items'].update(maxLength=65536, pattern=r'^[^\u0000]*$')
    schemas['File']['properties']['text']['pattern'] = r'^[^\u0000]*$'
    schemas['File']['properties']['path']['pattern'] = (
        r'^(?!\.{1,2}(?:/|$))[A-Za-z0-9_.-]+(?:/(?!\.{1,2}(?:/|$))[A-Za-z0-9_.-]+)*$')
    templates = ['python-v1', 'summary-v1'] if vm else ['python-v1']
    schemas['Create']['properties']['template']['enum'] = templates
    schemas['Create']['properties']['budget_u']['minimum'] = max(140, service.hold)
    schemas['Create']['properties']['budget_u']['description'] = 'Sandbox ceiling in micro-USD within task cap.'
    schemas['File']['properties']['path'].update(maxLength=240, description='Relative ASCII segments, no . or ..')
    schemas['File']['properties']['text']['description'] = 'Up to 65536 UTF-8 bytes.'
    schemas['Box']['properties']['state']['enum'] = (['STARTING', 'QUARANTINE'] if vm else []) + [
        'READY', 'PAUSED', 'STOPPING', 'TERMINATED']
    limits = {k: UINT for k in vars(service.limits)}
    if backend == 'linux-dev' or vm:
        limits.update(live_terminal=dict(type='boolean'))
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
        meter['vm_bindings'] = dict(type='object',
            propertyNames=dict(type='string',pattern='^[0-9a-f]{32}$'),
            additionalProperties=obj(epoch=dict(type='string',pattern='^[0-9a-f]{32}$'),
                boot=dict(type='string',pattern='^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$')))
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

    if ((backend == 'linux-dev' or getattr(service,'guest_tty',False)) and not getattr(service,'profile_prefix','')
            and not str(getattr(service,'path','')).startswith(('postgres:', 'postgresql:'))):
        dimension = dict(type='integer',minimum=1,maximum=500)
        schemas['TerminalInput'] = dict(oneOf=[
            obj(input=dict(type='string',enum=['sum','count','quit'])),
            obj(rows=dimension,cols=dimension)])
        schemas['TerminalAck'] = obj(id=IDENTIFIER,seq=UINT)
        add('operations/{id}/terminal','terminal','TerminalAck','run','TerminalInput','post')
    operations = {op['operationId']: op for path in paths.values() for op in path.values()}
    for op in operations.values():
        op['responses']['default'] = reply('Request rejected. Retry only retryable failures with the '
                                           'same idempotency key and original payload.',
                                           dict(allOf=[ref('Error'), dict(properties=dict(retryable=dict(const=False)))]))
        if op['x-scope'] == 'owner':
            op['security'] = [{'ownerSession': []}]
        for p in op['parameters']:
            if p['in'] == 'path':
                p['schema'] = NAME if p['name'] == 'task' else IDENTIFIER
            elif p['name'] == 'Idempotency-Key':
                p['schema'].update(minLength=1, maxLength=128, pattern='^[!-~]+$')
            elif p['name'] == 'path':
                p['schema'] = schemas['File']['properties']['path']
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
    operations['events']['description'] = (
        'Resume after the last complete frame. EOF without exit, timeout or cancelled is inconclusive. '
        'Disconnecting a stream never cancels work. Use cancel and poll to confirm the outcome.')
    operations['events']['summary'] = 'Stream frames with read, run and files scopes'
    operations['events']['parameters'][-1].update(required=False, schema=dict(UINT, default=0, maximum=2**53-1))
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
    for op in operations.values():
        for status in ('429', '503'):
            op['responses'][status] = reply('Retry with original request within deadline',
                                            dict(allOf=[ref('Error'), dict(properties=dict(retryable=dict(const=True)))]))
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
    handler.operation = operation
    need(not (url.scheme or url.netloc or url.fragment))
    query = unique_fields(parse_qsl(url.query, max_num_fields=10, strict_parsing=True,
                                    keep_blank_values=True, errors='strict'))
    params = {p['name']: p for p in operation['parameters'] if p['in'] == 'query'}
    need(query.keys() <= params.keys() and all(query.get(k) for k, p in params.items() if p['required']))
    if 'after' in query:
        need(re.fullmatch('[0-9]+', query['after']) and int(query['after']) <= 2**53-1)
    if 'path' in query:
        need(matches(handler.server.schemas, params['path']['schema'], query['path']))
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
    for param in operation['parameters']:
        if param['in'] == 'header':
            name = param['name']
            valid = matches(handler.server.schemas, param['schema'], handler.headers.get(name))
            if name == 'If-Match':
                need(valid, 412, 'REVISION')
            else:
                need(valid, 400, 'IDEMPOTENCY_REQUIRED')
    if 'requestBody' in operation:
        rule = operation['requestBody']['content']['application/json']['schema']
        if not matches(handler.server.schemas, rule, data):
            if operation['operationId'] in ('create', 'fork'):
                need(data.get('template') != 'node-v1', 422, 'TEMPLATE')
                budget = data.get('budget_u')
                need(type(budget) is not int or not 140 <= budget < handler.server.service.hold, 422, 'BUDGET')
            if operation['operationId'] == 'write' and isinstance(data.get('path'), str):
                need(matches(handler.server.schemas, handler.server.schemas['File']['properties']['path'],
                             data['path']), 422, 'PATH')
            raise Problem(400, 'INVALID')
    return data, query


def matches(schemas, rule, value):
    """Check the closed JSON Schema subset emitted by document, without SDK dependencies."""
    if '$ref' in rule:
        return matches(schemas, schemas[rule['$ref'].split('/')[-1]], value)
    if 'not' in rule and matches(schemas, rule['not'], value):
        return False
    if 'oneOf' in rule and sum(matches(schemas, r, value) for r in rule['oneOf']) != 1:
        return False
    if not all(matches(schemas, r, value) for r in rule.get('allOf', ())):
        return False
    if 'const' in rule and (type(value) is not type(rule['const']) or value != rule['const']):
        return False
    if 'enum' in rule and value not in rule['enum']:
        return False
    kind = {dict:'object', list:'array', int:'integer', str:'string', bool:'boolean', type(None):'null'}.get(type(value))
    expected = rule.get('type', kind)
    if not kind or kind not in (expected if type(expected) is list else [expected]):
        return False
    if kind == 'object':
        if not value.keys() >= set(rule.get('required', ())):
            return False
        fields = rule.get('properties', {})
        for key, item in value.items():
            if 'propertyNames' in rule and not matches(schemas,rule['propertyNames'],key):
                return False
            child = fields.get(key, rule.get('additionalProperties', True))
            if child is False or (child is not True and not matches(schemas, child, item)):
                return False
    if kind == 'array':
        if not rule.get('minItems', 0) <= len(value) <= rule.get('maxItems', len(value)):
            return False
        if 'items' in rule and not all(matches(schemas, rule['items'], item) for item in value):
            return False
        if rule.get('uniqueItems') and len(value) != len(set(value)):
            return False
    if kind == 'integer':
        return rule.get('minimum', value) <= value <= rule.get('maximum', value)
    if kind == 'string':
        if not rule.get('minLength', 0) <= len(value) <= rule.get('maxLength', len(value)):
            return False
        try:
            value.encode('utf-8')
        except UnicodeEncodeError:
            return False
        if 'pattern' in rule and not re.fullmatch(rule['pattern'], value):
            return False
        if rule.get('format') == 'date':
            from datetime import date
            try:
                return date.fromisoformat(value).isoformat() == value
            except ValueError:
                return False
    return True


def check_response(handler, status, value):
    schemas = handler.server.schemas
    operation = getattr(handler, 'operation', None)
    responses = operation['responses'] if operation else {}
    response = responses.get(str(status))
    if status >= 400:
        error = response or responses.get('default')
        rule = error['content']['application/json']['schema'] if error else ref('Error')
        valid = matches(schemas, rule, value) and value['retryable'] == (status in (429, 503))
    elif not response:
        valid = False
    elif status == 204:
        valid = value is None
    elif 'text/event-stream' in response['content']:
        rule = response['content']['text/event-stream']['x-frame-schema']
        valid = type(value) is list and all(matches(schemas, rule, item) for item in value)
    else:
        valid = matches(schemas, response['content']['application/json']['schema'], value)
    need(valid, 503, 'INVALID_RESPONSE')
