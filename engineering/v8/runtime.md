# Runtime qualification

Ubuntu WSL2 with KVM API 12 supports VM creation, Firecracker 1.19.0, guest vsock and encrypted restart tests using the trusted fixtures. Use a fresh ordinary user session. Run [the replay](replay.sh) serially with Node 24 on PATH, PostgreSQL 18, Python dependencies, Bubblewrap, private assets and the offline caches described in [source reuse](source-reuse.md). Retain the per-drill user scopes, one-minute watchdog and two-second stop budget. Leave room for the host on the approximately 7 GiB development machine.

The [Jailer report](jailer.md) distinguishes cgroup format and ownership failures from KVM. SMT remains enabled. Production still requires the original isolated physical host, qualified guardian, resource enforcement including I/O, independent reviews and measured load gates.
