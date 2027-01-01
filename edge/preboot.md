# Offline edge checks for W08

Run `python3 -B -m unittest edge.test_policy` from the checkout. Twelve tests passed on Windows and Ubuntu WSL2. No listener, DNS lookup, external request, workload, real secret or privileged rule change is involved. Issuance records distinguish preview, package and invalid actions without retaining unrecognized text.

## Boundary

Use one trusted `Edge` per local database and process. Supply independent verifier and membership functions at construction. They must check authenticated actor identity, operation scope, host and workload binding, freshness and revocation using authoritative records. Test predicates are synthetic. Never populate the principal from a URL or unverified header. A control bearer alone cannot authorize a preview.

Call `admit` with a fresh globally unique sandbox ID or a higher epoch for that sandbox. Verification requires all named host controls. Durable highest epochs survive restarts. A higher accepted epoch closes prior grants and resets the one-hour workload lifetime. Restart loses grants and requires fresh admission. Successful evaluation only admits the offline fixture. It cannot start a VM or attest to an actual network namespace.

Call `issue` to obtain a one-use, 30-second capability, retained as a digest. Keep it out of URLs and logs. Each workload can obtain 60 grants per rolling minute. Consumption binds the authenticated viewer, organization, project, task, execution, epoch and action. Preview requires a matching separate origin, exact workload path, GET and port 8080. The response is fixed plain text with sandbox CSP, no cookies and no caching. The synthetic package action accepts exactly one reserved .invalid URL and one documentation IP. No redirect, alternate address or private target can pass. The broker authenticates each package read with a workload-bound single-use challenge. Its synthetic shared credential stays in process memory. A serialized database update caps delivered package bytes at 100 MiB per task across restorations.

Call `revoke` to drop an execution or `shutdown` to halt the process's policy engine immediately. Preview has no long-lived connection. Issuance and read decisions record wall time, workload hash, action, outcome and bytes. SQLite triggers reject ordinary update and deletion. Administrators with file access can still modify the database. Send production evidence to independently protected storage. Audit write failure withholds output.

## Release remains blocked

Real host routing, independent signed evidence, authenticated ingress, off-host secret custody, per-principal perimeter throttling and active-stream revocation require separate integrations. Before enabling networked workloads, verify dual-stack deny rules and independent isolation on authorized hardware before boot and after restoration. Retain deny-only networking and drain affected workloads if evidence is incomplete. A fixture success never opens a production destination.
