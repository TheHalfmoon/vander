"""Run a fresh Firecracker development cell under Ubuntu WSL and drive it from Windows Edge."""
import argparse
import http.client
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time


def host(assets):
    import select
    import signal
    os.umask(0o077)
    owner = input().strip()
    with tempfile.TemporaryDirectory() as tmp:
        command = [sys.executable, "-B", "-m", "control", "--backend", "firecracker-dev",
                   "--db", str(Path(tmp) / "cell.db"), "--assets", str(assets.resolve(strict=True)),
                   "--workers", "2", "--port", "0"]
        with subprocess.Popen(command, env=dict(os.environ, VANDER_OWNER=owner),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True) as server:
            try:
                if not select.select([server.stdout], [], [], 25)[0]:
                    raise TimeoutError("VM server startup timed out")
                line = server.stdout.readline().strip()
                prefix = "Vander firecracker-dev listening on http://127.0.0.1:"
                if not line.startswith(prefix):
                    raise RuntimeError("unexpected VM server response")
                print(int(line[len(prefix):]), flush=True)
                select.select([sys.stdin], [], [], 120)
            finally:
                if server.poll() is None:
                    server.send_signal(signal.SIGINT)
                try:
                    server.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    server.kill()
                    raise
            if server.returncode:
                raise RuntimeError("VM server shutdown failed")


def run(assets):
    owner = secrets.token_hex(32)
    command = ["wsl", "-d", "Ubuntu", "--exec", "python3", "-B", "web/cross_vm.py",
               "--host", "--assets", str(assets).replace("\\", "/")]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        try:
            proc.stdin.write(owner + "\n")
            proc.stdin.flush()
            port = int(proc.stdout.readline())
            for _ in range(20):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                try:
                    connection.request("GET", "/overview")
                    if connection.getresponse().status == 200:
                        break
                except OSError:
                    pass
                finally:
                    connection.close()
                time.sleep(.25)
            else:
                raise RuntimeError("WSL localhost forwarding unavailable")
            subprocess.run([sys.executable, "-B", "web/check_overview.py", "--vm"], timeout=80,
                           env=dict(os.environ, VANDER_OWNER=owner, VANDER_TEST_PORT=str(port)), check=True)
        finally:
            proc.stdin.close()
            proc.wait(timeout=25)
        if proc.returncode:
            raise RuntimeError("WSL host exited with error")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--host", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    (host if args.host else run)(args.assets)
