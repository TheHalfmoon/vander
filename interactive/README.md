# Local session consent and build admission

These are independently testable W11 and W13 components. The HTTP service does not expose a guest, graphical session or image builder. Run from the repository root with Python 3.11+.

```sh
python -B -m unittest -v interactive.test_session builds.test_policy
node --test interactive/session.test.ts
python -B -m interactive.browser_check
```

The first command uses only the standard library. The Node test needs Node 24 with TypeScript support and Python on PATH (python on Windows, python3 on Linux). It runs [SessionClient](session.ts) against the live HTTP handler with a synthetic page, including takeover, role separation, recording and revocation. A second test mutates the in-memory Python session gate in an isolated subprocess and requires the revoked-during-capture regression to fail. The source checkout is unchanged. The browser check requires a separately installed [Playwright for Python](https://playwright.dev/python/docs/api/class-browsercontext) and Microsoft Edge. The check is separate from discovery, fails if its prerequisites are missing and never downloads a browser. No external runtime or browser is bundled. Verify licenses before distribution.

## Try the local viewer

Use a private PowerShell terminal on a trusted Windows PC with Playwright and Microsoft Edge already installed. The viewer requires its own secret. Keep it separate from the control service.

```powershell
$env:VANDER_SESSION_OWNER = python -B -c "import secrets; print(secrets.token_urlsafe(32))"
try {
    Write-Host $env:VANDER_SESSION_OWNER
    python -B -m interactive.live
} finally {
    Remove-Item Env:VANDER_SESSION_OWNER
}
```

Open the printed loopback URL in two windows. In **Owner permissions**, enter the private owner secret and choose **View only** or **Allow version edits**. Copy only the resulting invitation to the second window and click **Join** within 30 seconds. A viewer can watch the offline release form for 60 seconds from invitation. With permission, enter a version such as `v2.1` and choose **Update version**. Re-enter the owner secret and choose **Revoke** to end access. Stop the process with Ctrl+C.

Choose **Allow screenshots and recording** for a separate review session without version edits. Reviewers can take a still image, start and pause recording, and inspect the most recent stored image. Recording stores frames as they are requested. It starts off. A valid viewer attempting to start recording without consent loses access immediately, purges the ring and disables recording for that server process. Restart only after reviewing the incident. View and edit invitations remain available.

Re-enter the owner credential and choose **Check session activity** to see recent actions, retained frame count, dropped frames and the most recent revocation time. The time measures the local gate operation including lock acquisition in nanoseconds. It excludes HTTP queuing, browser polling delay and image delivery. Drops count frames rejected after capture, interrupted recording and ring eviction. Counts are cumulative for the process. They do not measure packet loss. Run `python -B -m interactive.live_check` for an Edge acceptance test with two browser contexts. It covers view-only denial, single use, role separation, origin checks, a changed PNG after input, recording, playback, owner reporting and purge on revocation.

The standalone server binds only to 127.0.0.1 on an ephemeral port. Each request for a frame authenticates a bearer handle and checks consent. The viewer polls 300 ms after each frame. Closing the viewer stops polling. The live server checks expiry on each access and on an independent 100 ms sweep. This clears stored frames even if the viewer disconnects. Scheduling and lock contention can delay cleanup. Embedded callers should run Session.watch_expiry() as a context manager for the lifetime of the service. The same synthetic form persists between grants until shutdown. Viewers may retain delivered images. Use synthetic data only. This local HTTP tool has no TLS or external identity provider. Never forward the port or expose it through a proxy. It offers no arbitrary navigation, file transfer, keyboard injection or host desktop access.

## Session limits

Session.invite issues a single-use grant to a specific authenticated tenant and viewer for 30 seconds at most. Exchange returns an opaque session handle. The default scope permits viewing only. Explicit input, capture and record scopes require owner consent. Replacing the viewer invalidates old handles and clears recorded frames. Keep secrets out of logs. All authenticated identities and callbacks must come from trusted code, never raw user parameters.

The fixture uses one offline Chromium context and a fixed synthetic page with JavaScript and downloads disabled. It verifies granted input, screenshot, recording, playback, then denied interactions and unchanged text after revocation. The live view primitive is frame polling. Storage is a bounded in-process ring of 16 PNG frames up to 1 MiB each. Expired handles cannot be used. Call revoke on disconnect or shutdown. No guarantees of erasure of previously delivered frames or memory overwrites. The local audit list is ephemeral. A user can capture visible data outside the app. No real desktop, network stream, remote control bridge or untrusted content is allowed here. Require separate VM isolation, authenticated transport, viewer indicators, expiry timers, durable audit and measured revocation before offering remote sessions.

## Build limits

[Build policy](../builds/policy.py) compares input manifest bytes with a trusted out-of-band SHA-256 allowlist and validates referenced descriptors, Linux amd64 configuration and exact blob sizes and digests against a restricted [OCI manifest](https://github.com/opencontainers/image-spec/blob/v1.1.1/manifest.md) subset. The allowlist is a trusted operator input and must never be selectable by the submitter. Inputs are already local bytes. Admission does not fetch, decompress, unpack, execute, verify signatures, inspect the contents of archives, scan for vulnerabilities or authorize boot. Even an approved digest can contain unsafe files. Keep custom image execution disabled until independent supply-chain qualification and isolated build workers exist.

Volumes uses a local SQLite database with a unique volume ID and tenant-bound writer epoch. A second connection cannot attach while a writer is recorded. The trusted caller must establish fencing before detach. Stale epochs cannot detach a new lease. If the writer cannot be fenced, leave the lease in place. No block devices are mounted and no credentials are needed. External durable fencing evidence, encryption, backup, export and recovery remain required before actual deployment.
