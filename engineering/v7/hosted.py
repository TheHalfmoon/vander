"""Hosted CLI startup and API denial checks under pg_virtualenv only."""
import http.client
import json
import os
from pathlib import Path
import select
import secrets
import subprocess
import sys
from unittest import TestCase

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from control import migration
from engineering.v6.pg_cutover import fixture
from enterprise.pg_identity import install


def main():
    admin,urls=fixture()
    migration.migrate(urls['migrate6'])
    options=[sys.executable,'-B','-m','control','--backend','linux-dev','--port','0',
             '--provisioned','--tenant-schema','expanded']
    env=dict(os.environ,VANDER_DB=urls['client6'],VANDER_OWNER=admin.owner,
             VANDER_STATEMENT_HEX=secrets.token_hex(32))
    refusal=subprocess.run(options+['--hosted'],env=env,capture_output=True,timeout=12)
    assert refusal.returncode and b'ENROLLMENT_REQUIRED' in refusal.stderr
    key=Ed25519PrivateKey.generate()
    install(admin.path,'https://login.internal','lab',key.public_key().public_bytes_raw())
    with TestCase().assertRaises(migration.Incompatible):
        migration.migrate(urls['migrate6'],rollback=True)
    for flags in (['--hosted'],[]):
        with subprocess.Popen(options+flags,env=env,stdout=subprocess.PIPE) as server:
            try:
                assert select.select([server.stdout],[],[],15)[0]
                port=int(server.stdout.readline().rsplit(b':',1)[1])
                for method,path,body in [
                    ('GET','/v1/tasks/demo-task/statement',None),
                    ('POST','/v1/keys',dict(project='demo',task='demo-task',scopes=['read'],ttl_s=300))]:
                    connection=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
                    try:
                        headers={'Authorization':'Bearer '+admin.owner}
                        if body:
                            headers.update({'Content-Type':'application/json','Idempotency-Key':secrets.token_hex(16)})
                        connection.request(method,path,json.dumps(body) if body else None,headers)
                        response=connection.getresponse()
                        result=json.load(response)
                        assert response.status==403 and result['code']=='OWNER_MFA',(path,response.status)
                    finally:
                        connection.close()
            finally:
                server.terminate()
                server.wait(timeout=10)
    print('PASS missing enrollment refused, downgrade refused, operator keys and statements denied with and without flag')


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    main()
