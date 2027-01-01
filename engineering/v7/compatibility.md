# W19 / R071 - SDK lifecycle results

The [live check](../../migration/sdk_live.py) passed on WSL Ubuntu with the generated Python clients from E2B 2.68.1 and Daytona API 0.190.0. Each client drove a fresh Vander loopback HTTP service in simulation mode. No provider service or guest VM ran. This is a controlled migration experiment. Neither high-level SDK is certified as a drop-in replacement.

## What ran

**Bridge** means a generated SDK call blocked until the matching Vander HTTP operation completed. **Native** means the Vander Python client performed the check directly. **Open** means the generated client path was unverified.

| Operation | E2B | Daytona | Evidence and limits |
|---|---|---|---|
| Authentication and errors | Bridge | Bridge | Synthetic X-API-Key or Bearer header validated in child. A separate task-scoped key authenticated to Vander. Revocation produced HTTP 401 AUTH parsed by E2B and a typed UnauthorizedException in Daytona. |
| Create | Bridge | Bridge | Private python-v1, internet disabled. Each SDK parsed the actual sandbox ID. The lab assigned 5,000 micro-USD per box and a 600-second TTL, explicit in E2B and locally chosen for Daytona. |
| Retry | Bridge | Bridge | A second explicit SDK create reused the same Vander key and operation. Inventory ruled out duplicates. Automatic retries, network faults and backoff remain open. |
| Upload and download | Native | Native | UTF-8 text round trip in each created sandbox. Provider file protocols and binary data remain open. |
| Execute and stream | Native | Native | Simulated cat, stdout, exit 0, SSE replay after sequence 1 and missing file exit 1. No provider command transport or live guest output. |
| Cancellation | Open | Open | Separate native HTTP probe on a linux-dev queue without a worker. Cancelled pending pwd, replayed the cancel key and verified a cancelled event. In-flight cancellation remains open. |
| Pause and resume | Bridge | Open | E2B memory=false, PAUSED then READY with file retained. No memory restoration, boot or TTL reset claim. Daytona stop remains unmapped. |
| Fork | Bridge | Open | One child received the file, then writing the child left the parent unchanged. Simulator file copy only. |
| Termination | Bridge | Bridge | Explicit delete for every created ID, including the E2B child. |
| Cleanup | Native | Native | Exact terminated inventory, final usage with no holds and task receipt reconciled to summed spend. Temporary databases discarded on exit. |

The [isolated child](../../migration/sdk_capture.py) uses intercepted HTTPX and urllib3 transports inside Bubblewrap with external sockets blocked. Its pipe carries only generated method, path and JSON body to the parent. The parent checks the expected sequence, exact body and dynamic resource IDs before dispatch. It sends back provider-shaped JSON with synthetic metadata and the observed IDs or denial. The bridge has no provider-facing listener. The child never receives Vander tokens. No provider identity, snapshot, filesystem or billing data crosses into the lab.

## Reproduce from repository root

Use the [existing lock and prerequisites](../v6/compatibility.md) on Ubuntu x86-64. The first command alone fetches public archives. Skip it for an existing verified cache.

```sh
python3 -B -m migration.sdk_check ../sdk7 --fetch
python3 -B -m migration.sdk_live ../sdk7
python3 -B -m migration.sdk_check ../sdk7
python3 -B -m unittest migration.test_sdk migration.test_sdk_live migration.test_adapter
```

Only the second command exercises the synchronous bridge. The third command retains the earlier synthetic response fixtures followed by sanitized request replay. The 12 unit tests passed separately on Windows and require no upstream packages. They include rejection of changed create fields before a reply. No packages are installed or bundled.
