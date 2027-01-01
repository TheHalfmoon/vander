# Run a measured task on a local microVM

The trusted profile runs a fixed integer summarizer inside Firecracker. Only synthetic input is eligible. All balances are test credits. Ubuntu WSL2 runs as the signed-in Linux user. Prepare the [pinned assets](../v3/wsl.md) on a clean machine with systemd user scopes, KVM API 12 and Python cryptography available. Keep them outside the checkout. No privileged host setup occurs.

```sh
umask 077
python3 -B -m supply.dev_assets ../dev-assets
python3 -B -m supply.dev_modules ../dev-assets/modules
python3 -B distribution/accept_vm.py --assets ../dev-assets
```

The last command builds from Git blobs, signs twice using a disposable issuer for the upgrade drill, installs into a separate directory and runs the packaged client. Follow the [durable installation instructions](../../distribution/README.md) with an independently pinned issuer for retained use. Installer qualification covers a private local cell. It cannot authenticate the release issuer for you.

## Interactive path

In a reviewed checkout with private, empty storage, supply a random VANDER_OWNER and optionally a separate random 32-byte key encoded in VANDER_STATEMENT_HEX to the controller only. Avoid shell history, logs and browser storage. Use a dedicated operator account. Run this from the checkout in Ubuntu.

```sh
python3 -B -m control --backend firecracker-dev --db ../private/cell.db --assets ../dev-assets --port 8787
```

Open http://127.0.0.1:8787/overview. Use the console or [clients](../../clients/README.md). The owner posts organizations, projects and tasks in parent order, then issues a task key. The key must follow the task because its permissions bind to that record. The following code assumes an empty catalog and a trusted local operator session.

```python
import os, uuid
from clients.vander import Client
owner = Client(os.environ["VANDER_OWNER"])
def add(path, **values):
    return owner.request("POST", "/"+path, body=dict(values, cap_u=3000), key=uuid.uuid4().hex)
add("organizations", org="trial")
add("projects", org="trial", project="numbers")
add("tasks", org="trial", project="numbers", agent="reader", task="sum")
key = owner.issue("numbers", "sum")
try:
    c = Client(key["token"])
    with c.sandbox(task="sum", budget_u=3000) as box:
        c.write(box, "data.json", "[1,2,5]")
        first = list(c.run(box, ["json-summary", "data.json"]))
        c.pause(box)
        c.resume(box)
        print(first, list(c.run(box, ["last-result"])))
    print(c.receipt("sum"))
finally:
    owner.revoke(key["id"])
```

For direct controller use with signing enabled, fetch owner-only GET /v1/tasks/sum/statement. Verify using control.evidence.verify(document, "sum", key_bytes) on a trusted verifier. The shared HMAC key allows its holder to sign. Independent, nonrepudiable meter evidence remains outstanding. The managed launcher has separate export and backup paths. Keep exports private.

## Boundaries and failure behavior

* One SQLite writer owns a database. A durable create operation reserves 600 microdollars under the development tariff before dispatch. Admission considers local slots and [E2B memory policy](source-reuse.md). A single local cell has no remote placement authority.
* A separate systemd scope enforces lifetime and delegates CPU, memory and PIDs. The guest has 256 MiB. Staged files become bounded integers on VSOCK. A file write stores input at the controller, and execution passes the values to the guest. No shell, arbitrary executables, network device or untrusted images. API events stream completed guest output and exit via SSE. Intermediate guest stdout is unavailable.
* The 45-second worker deadline, command limit, periodic samples and full hold bound exposure. CPU uses cumulative cgroup usage. RAM uses provisioned MiB while running. Snapshot storage integrates rounded MiB over sampled intervals. The first and last instants within each sampling interval are approximate. Blocking operations can delay the next sample. No subsecond enforcement SLA or real collections.
* Pause writes guest RAM, then reaps the VMM. Resume verifies the snapshot, loads a new VMM and checks guest state. Explicit resume remains mandatory. Temporary state belongs to the session. Restart fences and waives interrupted work. Inspect the original operation after replay. Never retry a lost create with a new idempotency key.
* A previously measured session without its scope binding fails closed. Preserve the database and quarantine for independent investigation. The linux-dev witness verifier separately accepts an Ed25519 proof binding operation, box, lease, task and deadline. Tests use a synthetic signer. A real independent authority and fleet deployment remain open.
* Stop admissions, terminate guests, revoke keys and drain before backup. For a bad release, keep the previous drained copy offline. Use a higher signed sequence with a reviewed compatible build. The VM installer rejects rollback and conversion. Never rewind accepted writes.
