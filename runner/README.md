# Trusted Linux development worker

Run as a regular user on a merged-/usr Ubuntu system with Python 3.11+, GNU coreutils, bubblewrap and working user namespaces. From the repository root run:

```sh
python3 -B -m unittest -v runner.test_worker
python3 -B -m runner.bench
```

The benchmark prints 100 verified local Python runs and nearest-rank percentiles. Wall time includes namespace startup and output delivery, excluding staging. CPU and peak RSS come from Linux wait4 on the workload PID inside the namespace. Peak RSS may include pages inherited at spawn. These figures cannot qualify VM performance or billing.

Call `runner.worker.run(argv, files, timeout_s, emit, cancelled=None)` with a text dictionary. Each call stages at most one flat file of up to 1 MiB under a private temporary directory and mounts it read-only at /workspace. Use only trusted data. The child sees a read-only /usr and shares the Linux kernel. Bubblewrap unshares networking and PID namespaces. There is no VM, cgroup budget or hostile tenant support.

* `python hello.py` or `python3 hello.py` executes only the exact uploaded `print('ok')` with either quote style and an optional final LF.
* `json-summary data.json` reports count, sum, min and max for a JSON array of signed 64-bit integers. Invalid input returns exit 65.
* `cat`, `wc` and `sha256sum` take one uploaded filename. `echo` prints literal arguments. `pwd` reports /workspace.
* `stream-demo` emits three lines across stdout and stderr. `wait` sleeps ten seconds for deadline tests.
* `pty-demo sum count` exchanges a fixed menu with a private Linux pseudoterminal. Supply up to seven `sum` or `count` choices. The worker automatically sends `quit`. A lone `wait` leaves the menu idle for cancellation or timeout. A trusted local caller can instead pass `["pty-demo"]` and a short `reply=` callback that returns one allowed choice per prompt, ending with `quit`. See the [terminal drill](../engineering/v6/pty.md).

Callbacks receive channel and text, preserving LF. Keep callbacks short. Cancellation is checked about every 80 ms while draining and raises RuntimeError. The in-namespace timer kills a workload at its deadline (exit 124). A separate GNU timeout guards the entire command with 250 ms setup allowance and a 100 ms kill grace. Monitor failure raises RuntimeError. Unsupported input raises ValueError.
