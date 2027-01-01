# Live terminal in the bilingual console

Connect with a task key that has read, run and files scopes. Select a ready
sandbox and choose **Start session** below the file and single-command editors.
The ordinary Linux or Firecracker system response includes a boolean `live_terminal` derived from the
worker eligibility check. The console leaves Start disabled if the flag is
missing or false. Cancel job also requires stop permission.

This trusted exercise uses the [fixed calculator](terminal.md) on the built-in
SQLite worker. Set rows and columns from 1 to 500 and choose Resize. Sum and
Count return 21 and 3. Quit closes the guest. The server applies its command
deadline, three seconds by default. Use the transcript to confirm delivery.
An accepted request can still be interrupted.

Reconnect resumes within this tab at the last complete output frame. A 410
means the output has expired. Clearing the session, changing sandboxes or
leaving the page discards the local transcript and cursor. These actions do
not stop a job. Use Cancel job to request a stop.

## Local verification

From the repository root on Windows with Python Playwright, Edge and an
unprivileged WSL distribution with Python 3.11+ and bubblewrap, run
`python -B web/check_terminal.py`. The test creates a temporary SQLite service
with an eight-second command limit and disposable credentials. Browser
requests stay on its loopback origin.

The test injects a missing capability, a partial event stream and HTTP 410.
It exercises the real worker for ordinary commands, cursor replay, resize,
calculator replies, clean exit, cancellation and timeout. It checks Arabic
layout at 360 CSS pixels and verifies that the final sandbox hold is zero.
Use the separate [retention test](terminal.md) to exercise wall-clock expiry.
The browser test does not qualify hosted workers or untrusted code.

Use python -B web/check_terminal.py --vm ABSOLUTE_LINUX_ASSET_DIR for the guest variant. Windows Edge uses a disposable Ubuntu WSL service and a task-scoped key. The real Firecracker test connected to the active summary guest and passed interrupted stream recovery, 37 by 103 resize, both calculations, quit, RTL cancellation, timeout, simulated expiry and budget release. The initial browser driver tried to edit the locked guest command. The corrected driver verifies the fixed command before running it.
