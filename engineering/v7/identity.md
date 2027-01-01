# R029 Â· Hosted enrollment and revocation

Use a dedicated PG18 database with the expanded tenant schema, a trusted controller login in `vander_service`, and read committed isolation. Provision projects and tasks before enrollment. Stop older binaries and drain all boxes and jobs. On a trusted administrative connection call `enterprise.pg_identity.install(admin_dsn, issuer, audience, public_key)` once with the pinned Ed25519 administrative public key. Keep its returned random scope for the provider's signed updates. The installation transaction disables existing memberships, revokes prior credentials, records the policy and writes an audit event and outbox record. A failure rolls the whole transaction back.

Run the controller with `--provisioned --tenant-schema expanded --hosted`. Startup requires enrollment. Each updated replica also checks the database on each request, even without the switch. A mismatch between enrollment history and the schema denies access. Hosted projects deny bootstrap credentials, local membership administration and direct team issuance. The controller is trusted with database writes. Do not give its login to tenants, workers or the provider.

## Provider adapter

Construct `HostedOIDC(service)` in the trusted integration. Use `rotate` to install the issuer's short-lived signing JWK and `synchronize` to install a complete membership list. Use the signed JWT profiles in [the drill](identity.py). The administrative key signs each update with issuer, audience, database scope, issuance and expiry. The key and directory maintain separate increasing generation counters. The compact input limit is 8192 characters. Split deployments into dedicated cells if their full signed snapshots exceed that limit.

A snapshot maps one subject per project to a unique member and one role among owner, lead, developer and observer. Omission, substitution or a changed role revokes keys and invalidates pending challenges. A signed `offboard` tombstones a subject across projects permanently. An attempted re-add rejects the complete snapshot. For an ordinary accidental removal, submit a corrected higher generation and log in again. Never undo enrollment by dropping its schema or restoring old bearer tokens.

Call `begin(subject, project, task)` and keep the returned session in trusted server state. Forward only the authorization request to the issuer. Supply the provider's trusted redemption adapter to `complete` with the returned state and code. Pass `owner=True` for an owner session. Successful login requires a single-use challenge, S256 PKCE, matching state, a signed audience and nonce, and recent password plus OTP or hardware authentication. Owner sessions authorize key creation and revocation for the bound project and task. Only the initial creation response contains a secret.

Login, updates and key issuance take the same exclusive PostgreSQL transaction lock. Regular requests take a shared lock and read current membership. If issuance commits first, offboarding revokes the newly issued key too. If removal commits first, the pending login or issuance fails. Revocation controls subsequent access. It does not stop work already running.

## Local replay

Run sequentially from the repository with PostgreSQL 18, psycopg and cryptography installed.

```sh
pg_virtualenv -t -v 18 python3 -B engineering/v7/identity.py
pg_virtualenv -t -v 18 python3 -B engineering/v7/hosted.py
python3 -B -m unittest enterprise.test_oidc enterprise.test_bridge control.test_team control.test_service
```

The drill uses two separate controller instances and connections, a disposable local provider, and a third connection observing the waiting advisory lock. It exercises a failed sync after writes, retries the same generation, checks idempotency and reassignment, and verifies zero unrevoked credentials after the race. The HTTP drill covers startup and bootstrap denial. No managed tenant, external network login, commercial provider agreement or production security qualification is implied.
