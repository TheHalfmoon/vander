"""Disposable PG18 hosted identity drill. No live provider or user credentials."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
import psycopg
import time
import sys
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from control import migration, owners, team
from control.service import Service, Problem
from control.store import uid
from engineering.v6.pg_cutover import fixture, permissions
from enterprise.test_oidc import Provider, jwt, b64
from enterprise.pg_identity import HostedOIDC, install


def run():
    test = unittest.TestCase()
    admin, urls = fixture()
    migration.migrate(urls['migrate6'])
    def replica():
        return Service(urls['client6'],admin.owner,clock=lambda:500,mode='linux-dev',bootstrap=False)
    left, right = replica(), replica()
    with test.assertRaises(Problem):
        owners.require_hosted(left)
    spec = dict(task='demo-task',project='demo',scopes=['read'],ttl_s=300)
    def issue(service, owner):
        return service.request('POST','/v1/keys',owner,spec,uid())[1]['token']
    legacy = issue(left,admin.owner)
    provider = Provider()
    root = Ed25519PrivateKey.generate()
    install_args = admin.path,provider.issuer,provider.client,root.public_key().public_bytes_raw()
    with admin.tx() as db:
        db.execute("INSERT INTO boxes VALUES('drain','demo-task','READY',1,700,500,NULL,NULL)")
    with test.assertRaises(PermissionError):
        install(*install_args)
    with admin.tx() as db:
        db.execute("UPDATE boxes SET state='TERMINATED' WHERE id='drain'")
    scope = install(*install_args)
    with test.assertRaises(Problem):
        issue(right,admin.owner)
    with test.assertRaises(Problem):
        right.request('GET','/v1/system',legacy)
    with test.assertRaises(Problem):
        team.assign(admin,'demo','user','lead')
    with test.assertRaises(Problem):
        owners.enroll(admin,'demo','alice')
    permissions(urls['client6'],["DELETE FROM vander_identity.disabled","UPDATE vander_identity.policy SET issuer='bad'"])
    a, b = HostedOIDC(left), HostedOIDC(right)
    def signed(kind, **claims):
        data = dict(iss=provider.issuer,aud=provider.client,scope=scope,iat=500,exp=800)
        data.update(claims)
        return jwt(root,dict(alg='EdDSA',typ='vander-'+kind+'+jwt'),data)
    a.rotate(signed('jwks',generation=1,keys=[dict(kid=provider.kid,kty='OKP',crv='Ed25519',
        alg='EdDSA',use='sig',x=b64(provider.signer.public_key().public_bytes_raw()))]))
    def sync(n, role='owner'):
        return signed('members',generation=n,members=[dict(sub='employee',project='demo',member='alice',role=role)])
    def begin():
        return a.begin('employee','demo','demo-task')
    def finish(challenge, owner=True, **claims):
        session, request = challenge
        code = provider.authorize(request,**claims)
        return b.complete(session,session.state,code,provider.redeem,owner=owner)['token']
    with test.assertRaises(PermissionError):
        begin()
    a.synchronize(sync(1))
    with test.assertRaises(PermissionError):
        b.synchronize(sync(1))
    with test.assertRaises(PermissionError):
        finish(begin(),amr=['pwd'])
    challenge = begin()
    owner = finish(challenge)
    with test.assertRaises(PermissionError):
        finish(challenge)
    request = uid()
    result = left.request('POST','/v1/keys',owner,spec,request)[1]
    key = result['token']
    with test.assertRaises(Problem) as duplicate:
        right.request('POST','/v1/keys',owner,spec,request)
    assert duplicate.exception.body['key_id']==result['id'] and 'token' not in duplicate.exception.body
    with test.assertRaises(Problem) as conflict:
        right.request('POST','/v1/keys',owner,dict(spec,ttl_s=301),request)
    assert conflict.exception.status==409
    with test.assertRaises(Problem) as foreign:
        right.request('POST','/v1/keys',owner,dict(spec,task='foreign'),uid())
    assert foreign.exception.status==404
    test.assertEqual(right.request('GET','/v1/system',key)[0],200)
    def denied(*tokens):
        for service in (left,right):
            for token in tokens:
                with test.assertRaises(Problem):
                    service.request('GET','/v1/system',token)
    with patch.object(right,'audit',side_effect=RuntimeError('rollback')):
        with test.assertRaises(RuntimeError):
            b.synchronize(sync(2,'observer'))
    test.assertEqual(right.request('GET','/v1/system',key)[0],200)
    b.synchronize(sync(2,'observer'))
    denied(key)
    with test.assertRaises(Problem):
        issue(left,owner)
    with test.assertRaises(PermissionError):
        finish(begin())
    observer = finish(begin(),False)
    test.assertEqual(left.request('GET','/v1/system',observer)[0],200)
    with test.assertRaises(Problem) as forbidden:
        issue(left,observer)
    assert forbidden.exception.status==403
    a.synchronize(signed('members',generation=3,members=[]))
    denied(observer)
    b.synchronize(signed('members',generation=4,members=[
        dict(sub='replacement',project='demo',member='alice',role='owner'),
        dict(sub='another',project='demo',member='bob',role='owner')]))
    replacement = finish(a.begin('replacement','demo','demo-task'),sub='replacement')
    another = finish(a.begin('another','demo','demo-task'),sub='another')
    new = left.request('POST','/v1/keys',replacement,spec,request)[1]
    assert new['id']!=result['id']
    with test.assertRaises(Problem) as forbidden:
        right.request('DELETE','/v1/keys/'+new['id'],another,{},uid())
    assert forbidden.exception.status==404
    b.synchronize(sync(5))
    denied(new['token'])
    owner = finish(begin())
    pending = begin()
    started, release, disabling = Event(), Event(), Event()
    audit = left.audit
    def pause(*args):
        audit(*args)
        started.set()
        assert release.wait(4)
    def offboard():
        disabling.set()
        b.offboard(signed('disable',sub='employee'))
    with ThreadPoolExecutor(2) as pool, patch.object(left,'audit',side_effect=pause):
        issuing = pool.submit(issue,left,owner)
        assert started.wait(3)
        removing = pool.submit(offboard)
        assert disabling.wait(3)
        with psycopg.connect(admin.path,autocommit=True) as probe:
            until = time.monotonic()+2
            while not probe.execute('''SELECT 1 FROM pg_locks WHERE locktype='advisory'
                                       AND objid=80731429 AND NOT granted''').fetchone():
                assert time.monotonic()<until, 'second controller did not contend'
                time.sleep(.01)
        release.set()
        raced = issuing.result(timeout=6)
        removing.result(timeout=6)
    denied(raced)
    with test.assertRaises(Problem):
        issue(left,owner)
    with test.assertRaises(PermissionError):
        finish(pending)
    with test.assertRaises(PermissionError):
        a.synchronize(sync(6))
    with test.assertRaises(PermissionError):
        begin()
    with right.tx() as db:
        assert not db.execute("SELECT 1 FROM credentials WHERE revoked=0").fetchone()
        assert not db.execute("SELECT 1 FROM audit a LEFT JOIN outbox o ON a.id=o.event WHERE o.event IS NULL").fetchone()
    with admin.tx() as db:
        db.execute("ALTER SCHEMA vander_identity RENAME TO unavailable")
    with test.assertRaises(Problem):
        issue(replica(),admin.owner)
    print('PASS PG18 hosted enrollment, PKCE/MFA, signed sync rollback, two-controller revocation, fail closed')


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    run()
