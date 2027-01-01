# Local OIDC and BYOC rehearsal

Use a private temporary directory, Python 3.11+ and cryptography 40+. All issuers, accounts and signed releases in the tests are synthetic. The tests create disposable signing keys and use an in-process provider.

```sh
python -B -m unittest enterprise.test_oidc enterprise.test_provider enterprise.test_bridge control.test_replica control.test_team byoc.test_operator
```

Windows and WSL each passed 21 cases. Six OIDC and two signed inventory cases are new. Keep the shared tests in a single cross-suite count.

## Enroll the client

1. Start two SQLite controllers on the same control file. Provision local members using `control.team.assign`. Both clients must use one separate trust database, the same resolved control path, HTTPS issuer, single client ID, pinned raw Ed25519 administrative public key and subject/project to member mappings. Supply these parameters to `enterprise.oidc.OIDC` in the same order as [Bridge](../../enterprise/README.md). The enrollment profile prevents reuse of a legacy assertion database.
2. Supply an offline signed generation through `rotate`. The operator signs a compact EdDSA JWT of type `vander-jwks+jwt` including iss, aud, the enrolled scope digest, iat, exp, a strictly increasing positive generation and keys. The sole key is an OKP Ed25519 signing JWK with kid, alg EdDSA, use sig and unpadded base64url x. Administrative validity is limited to 24 hours. Renew using a fresh key and kid. Keep the private root offline. Rotation invalidates outstanding challenges. Every exchange reads the current key from the shared database. Already issued task credentials retain their original expiry unless disabled.
3. Call `session, params = client.begin(subject, project, task)`. Keep session in the initiating server-side session and pass only params to the authorization endpoint. The registered callback is `https://controller.internal/oidc/callback`. Call `client.complete(session, state, code, redeem)` with the returned state and code. Supply a trusted token endpoint adapter accepting the code grant keyword arguments. Keep endpoint selection outside user input. The [local provider](../../enterprise/test_oidc.py) checks S256 PKCE and consumes each code once.
4. The accepted ID token profile requires an EdDSA JWT with the current kid and exactly iss, aud, sub, nonce, amr, auth_time, iat and exp. Require a fresh password plus OTP or hardware-key attestation since challenge issuance and expiry within 120 seconds of it. The issuer performs MFA. The client verifies the signed claim. The controller resolves membership and task scope locally. Deliver the resulting task token once through the trusted session. A failed issuance consumes the challenge.
5. Submit a root-signed `vander-disable+jwt` with the same issuer, audience, scope and time controls plus sub to `offboard`. Repeating a successful event is safe. Both SQLite files must use rollback journals in DELETE mode, synchronous FULL or stronger and a local filesystem supporting durable SQLite transactions. One attached transaction blocks future exchange, clears pending challenges, disables mapped members, revokes bound credentials and records audit and outbox events. A forced audit failure rolls back both files. An interruption between challenge consumption and credential issuance is covered by a separate membership race test.

## Verify a host offline

Pin a separate host key. Sign `inventory_message(policy, host)` from [the inventory adapter](../../enterprise/provider.py) on the trusted inventory side. Construct `SignedInventory` with that policy, pinned public key, host and detached signature. Call `rehearse` with the configured BYOC operator, authenticated operator tuple, worker count, release, inert package and two release signatures. The adapter authenticates the inventory and applies the existing private network, freshness and capacity checks before recording a release. It returns setup arguments, host address, observation time, version, digest and action. See [operator recovery](../../byoc/README.md) for the separate backup and deletion drill.

## Boundaries

The fixtures use an in-process authorization server and shared local storage. Browser redirects, real factor ceremonies, external directory feeds, TLS, protected key custody, trust database rollback protection and geographically separated replicas remain unverified. Disable leaves owner-issued credentials and existing workloads under their own lifecycle. Host signing authenticates the inventory source. It cannot attest firewall or capacity independently. Operator identity tuples still require a trusted caller. The BYOC drill stores inert releases, provisions no infrastructure and does not execute packages.
