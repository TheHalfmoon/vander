# Vander · Measured development edition

Run the bilingual sandbox console, issue a scoped key, fork a workspace and inspect the task receipt. **Use synthetic data only.** Command responses and metering are simulations by default. No hosted service, tenant code, payments or production isolation. Keep loopback private.

## Firecracker development evidence

The full source checkout includes an offline trusted Linux microVM fixture under lab/ and a reproducible hardware report in engineering/v3/wsl.md. It runs on a separate, explicitly selected development path and has no public endpoint. The [hardware record](supply/hardware.md) distinguishes local KVM success from physical qualification.

## Install and operate V3

Start with the [signed local installer](distribution/README.md). Keep simulation, trusted Linux and the [hardware trial](supply/trial.md) separate. The [offline federation bridge](enterprise/README.md) requires a pinned issuer. The [preboot checks](edge/preboot.md) never open a public port. See PR #4 for the full source, evidence and outstanding qualification work.

## Run a real trusted workload

Follow the [Linux development guide](engineering/v2.md) to run scoped commands, stream output, checkpoint files and inspect measured receipts. Use the bilingual console to switch between sandboxes, inspect files, fork a workspace and export receipts. [Firecracker qualification](supply/hardware.md) and commercial admission remain on hold.

تدعم النسخة تشغيل مهام لينكس محددة وقياس استهلاكها محليًا. لا تشغّل شيفرة عملاء أو بيانات حساسة.

## Try the simulator

From a fresh checkout of codex/vander-product-completion-v2 use Python 3.11+ with SQLite and Node 24 for the two-client smoke test. Use a private directory for data outside Git.

```sh
python -B docs/vander/verify.py
python -B -m control.accept
```

To use the console set VANDER_OWNER in a private terminal to a fresh random bearer. In a local POSIX shell run

```sh
umask 077
export VANDER_OWNER="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export VANDER_DB=../private/lab.sqlite
mkdir -p ../private
python3 -B -m control
```

Open http://127.0.0.1:8787/ locally. Transfer the bearer from the environment privately into the owner field. Issue a demo-task key, create a sandbox, save hello.py containing `print('ok')`, run it, terminate and open the receipt. Revoke the key before leaving. Stop with Ctrl+C. Rotate the owner by restarting with a new secret. Existing task credentials survive restart until revoked or expired.

## Engineering guides

- [API, operating limits and tests](engineering/README.md) · [OpenAPI target](docs/vander/api.json) · [SDKs, CLI and MCP](clients/README.md) · [Migration profiles](migration/README.md)
- [Bundle, install, backup and rollback](distribution/README.md) · [Runtime gates](supply/launch-review.md) · [Security plan](docs/vander/trust.md)
- [Checkpoints](snapshots/README.md) · [Session consent](interactive/README.md) · [Payment rehearsal](commercial/README.md) · [Margin analysis](economics/README.md)
- [Master Plan V1](docs/vander/README.md) · [Planning handoff](docs/vander/handoff.md) · [Offline planning dashboard](docs/vander/dashboard.html)

لا تستخدم بيانات عملاء أو مفاتيح حقيقية. الواجهة المحلية متاحة بالعربية والإنجليزية. التنفيذ والفوترة تجريبيان، والإطلاق التجاري معلّق.
