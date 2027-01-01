# W19 / R071 - SDK lifecycle results

The [live check](../../migration/sdk_live.py) passed on WSL Ubuntu with generated Python clients from E2B 2.68.1 and Daytona API 0.190.0. Each client drove a fresh Vander loopback HTTP service in two separate runs, simulation and Firecracker development. Only the latter booted real guests. Neither run contacted a provider or demonstrated drop-in compatibility with a high-level SDK.

The Firecracker bridge translates the `python-v1` request into Vander’s trusted `summary-v1` guest. It caps each lifetime at 45 seconds, including the E2B fork. The guest has no Python interpreter or shell. The E2B response still carries the requested template label for parsing. It does not describe guest capabilities.

## What ran

**Bridge** means a generated SDK call blocked until the matching Vander HTTP operation completed. **Native** means the Vander Python client performed the check directly. **Open** means the generated client path was unverified.

| Operation | E2B | Daytona | Evidence and limits |
|---|---|---|---|
| Authentication and errors | Bridge | Bridge | Synthetic X-API-Key or Bearer header validated in child. A separate task-scoped key authenticated to Vander. Revocation produced HTTP 401 AUTH parsed by E2B and a typed UnauthorizedException in Daytona. |
| Create | Bridge | Bridge | Each SDK parsed the actual private sandbox ID. No guest internet. Each box received 5,000 micro-USD of shadow budget. Simulation used 600 seconds, explicit in E2B and locally chosen for Daytona. Firecracker used 45 seconds. |
| Retry | Bridge | Bridge | A second explicit SDK create reused the same Vander key and operation. Inventory ruled out duplicates. Automatic retries, network faults and backoff remain open. |
| Upload and download | Native | Native | Vander file API round trip with text in simulation and synthetic integer arrays in data.json on Firecracker. The service stages the input for the guest. Provider file protocols and binary data remain open. |
| Execute and stream | Native | Native | Both runs checked stdout, exit 0 and SSE replay after sequence 1. Simulation ran cat and checked missing file exit 1. Firecracker ran json-summary and verified aggregate values. E2B recovery probes also used last-result. Provider command transports and incremental output timing remain open. |
| Cancellation | Open | Open | Separate native HTTP probe on a linux-dev queue without a worker. Cancelled pending pwd, replayed the cancel key and verified a cancelled event. In-flight cancellation remains open. |
| Pause and resume | Bridge | Open | E2B requested memory=false. Vander reached PAUSED then READY. Simulation retained the file. Firecracker restored RAM and returned the prior result without a new upload. This differs from the requested memory setting. Resume did not apply the requested 600-second timeout. Daytona stop remains unmapped. |
| Fork | Bridge | Open | Simulation copied the file. Firecracker required an extra native parent pause before fork and a native resume afterward. The child inherited the input and RAM result. Changing the child’s input and computing sequence 2 left the parent’s file and sequence 1 result intact. |
| Termination | Bridge | Bridge | Explicit delete for every created ID, including the E2B child. |
| Cleanup | Native | Native | Exact terminated inventory, final usage with no holds and task receipt reconciled to summed spend. Temporary databases discarded on exit. |

The [isolated child](../../migration/sdk_capture.py) uses intercepted HTTPX and urllib3 transports inside Bubblewrap with external sockets blocked. Its pipe carries only generated method, path and JSON body to the parent. The parent checks the expected sequence, exact body and dynamic resource IDs before dispatch. It sends back provider-shaped JSON with synthetic metadata and the observed IDs or denial. The bridge has no provider-facing listener. The child never receives Vander tokens. No provider identity, snapshot, filesystem or billing data crosses into the lab.

## Reproduce from repository root

Use the [existing lock and prerequisites](../v6/compatibility.md) on Ubuntu x86-64 with a verified cache. For the Firecracker run use an ordinary user with KVM access, delegated systemd scopes and [prepared guest assets](../../clients/README.md). Set VANDER_CELL_ASSETS to the asset directory. The following commands run offline.

```sh
python3 -B -m migration.sdk_live ../sdk7
python3 -B -m migration.sdk_live ../sdk7 --assets "$VANDER_CELL_ASSETS"
python3 -B -m migration.sdk_check ../sdk7
python3 -B -m unittest migration.test_sdk migration.test_sdk_live migration.test_adapter
```

The first two commands exercise the synchronous bridge. The third retains the earlier synthetic response fixtures followed by sanitized request replay. All 14 tests passed on WSL with guest assets, including rejection of changed create fields and an incorrect guest summary. The native guest test skips when VANDER_CELL_ASSETS is unset. Unit tests require no upstream packages.
