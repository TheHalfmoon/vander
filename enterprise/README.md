# Offline enterprise identity exchange

For the separate local OIDC authorization-code flow, signed key rotation, atomic
offboarding and authenticated BYOC inventory, see [the V6 rehearsal](../engineering/v6/identity.md).
The adapter assertion format below remains available for existing enrollments.

Use a trusted Python operator process with the SQLite development control plane. This library exchanges a short-lived signed assertion from a customer identity adapter for a scoped task credential. No network endpoint, browser redirect, password collection, public key discovery or upstream MFA ceremony is provided. The identity adapter must authenticate the person, verify both factors and sign only approved challenges. Configure the issuer and public key through an independent authenticated channel.

Run `python -B -m unittest -v enterprise.test_bridge control.test_team` from the repository root with cryptography 40+ installed. Tests use temporary databases and disposable in-memory keys. Never use a production signing key in a test.

## Operator integration

Use a dedicated restricted directory on encrypted storage. Protect the trust database and control database together. A trusted operator must provision project roles with control.team.assign before exchange. Only that operator can change membership. The example assumes an initialized Service, a preassigned observer named alice, a private directory called vault and a trusted 32-byte raw Ed25519 verification key.

```python
from enterprise.bridge import Bridge

bridge = Bridge(service, vault / "identity.db", "https://sso.internal", "lab",
                (vault / "issuer.pub").read_bytes(), {("employee", "demo"): "alice"})
nonce = bridge.challenge("employee", "demo", "demo-task")
# Save nonce in the initiating session and send the challenge to the identity adapter.
# After the adapter returns the signed compact JWT, retrieve nonce from that same session.
credential = bridge.exchange(assertion, nonce)
# Deliver credential["token"] once over the authenticated session. Never log it.
```

The issuer signs an EdDSA compact JWT with exactly the protected header `{"alg":"EdDSA","typ":"vander-login+jwt"}`. Encode header, claims and signature as unpadded base64url. Use exactly the following claims, substituting current UTC epoch seconds, the actual nonce and a fresh 16–128 character URL-safe token identifier.

```json
{"iss":"https://sso.internal","aud":"lab","sub":"employee","project":"demo",
 "task":"demo-task","nonce":"session-challenge","jti":"unique-id-per-login",
 "iat":500,"exp":610,"amr":["pwd","otp"]}
```

The only accepted MFA method sequences are password followed by OTP or hardware key (`["pwd","hwk"]`). The issuer attests to factor verification. The bridge verifies its signature and enforces the method policy. Issuance cannot predate the challenge. Expiry must be within 120 seconds of the challenge. Keep both clocks synchronized. The bridge consumes a challenge and assertion ID in a serialized transaction before requesting a 15-minute team credential. A crash or failed membership check requires a new challenge. Signed claims cannot grant roles. The existing team role controls scopes and the service checks project ownership of the task.

For offboarding call `bridge.disable("employee")` from trusted administration. This blocks further exchanges and calls team.assign with disabled for each mapped membership, revoking bound keys. Repeat after interruption until every call succeeds. The two databases do not share an atomic commit. Disable does not end existing workloads or revoke separately issued owner credentials. Stream upstream account changes through an authenticated adapter or perform this operation locally. There is no automatic directory synchronization.

The trust database pins the issuer, public key, audience, resolved control database path and mappings. Treat changes as a new enrollment. Stop exchange and revoke outstanding memberships before changing trust, restoring a backup or moving databases. Preserve disabled identities independently, reconcile assignments, and wait for outstanding assertions to expire before reopening. A replaced database at the same path cannot be detected by path checks. Keep production access closed pending independent provider, clock, recovery, custody and audit validation.
