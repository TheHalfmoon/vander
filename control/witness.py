"""One Linux supervisor per claimed command. Run as python -m control.witness."""
import ctypes
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tempfile
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import jobs
from .recovery import lookup, message
from .service import Service
from .store import need, uid


# The child imports only the allowlisted runner and receives no DB or signing
# credentials. Its result is never evidence of termination.
_RUN = """
import json, sys
sys.path.insert(0, sys.argv[1])
from runner.worker import run
def cancelled():
    print("check", flush=True)
    return sys.stdin.readline().strip() != "go"
def emit(channel, text):
    print(json.dumps([channel, text]), flush=True)
argv, files, timeout = json.loads(sys.stdin.readline())
try:
    stats = run(argv, files, timeout, emit, cancelled=cancelled, scratch=sys.argv[2])
except ValueError:
    sys.exit(65)
except RuntimeError:
    sys.exit(70)
print(json.dumps(["meter", stats]))
"""


def _exchange(worker, args, until, emit, cancelled):
    """Only workload input and lease checks cross the pipe to the runner."""
    worker.stdin.write(json.dumps(args).encode() + b"\n")
    worker.stdin.flush()
    stats = None
    pending = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(worker.stdout, selectors.EVENT_READ)
        while True:
            remaining = until - time.monotonic()
            need(remaining > 0 and selector.select(remaining), 503, "WORKER_TIMEOUT")
            chunk = os.read(worker.stdout.fileno(), 65536)
            if not chunk:
                need(not pending, 503, "TRUNCATED_FRAME")
                return stats
            pending.extend(chunk)
            need(len(pending) <= 8 * 1024 * 1024, 503, "FRAME_LIMIT")
            lines = pending.split(b"\n")
            pending = lines.pop()
            for line in lines:
                if line == b"check":
                    worker.stdin.write(b"stop\n" if cancelled() else b"go\n")
                    worker.stdin.flush()
                    continue
                channel, value = json.loads(line)
                if channel == "meter":
                    need(stats is None, 503, "METER")
                    stats = value
                else:
                    need(channel in ("stdout", "stderr") and type(value) is str, 503, "FRAME")
                    emit(channel, value)


def _subreaper():
    need(sys.platform == "linux" and os.geteuid() != 0, 403, "LINUX_ACCOUNT")
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    # PR_SET_CHILD_SUBREAPER adopts orphaned grandchildren across sessions.
    if prctl(36, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "PR_SET_CHILD_SUBREAPER")


def _drain(until):
    adopted = 0
    while True:
        try:
            pid, status = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:  # ECHILD after the direct child was reaped
            return adopted
        if pid:
            need(os.WIFSIGNALED(status) or os.WIFEXITED(status), 503, "WAIT")
            adopted += 1
        else:
            need(time.monotonic() < until, 503, "LIVE_DESCENDANT")
            time.sleep(.02)


def dispatch(service, key, meter=None):
    """Called only in a dedicated, single-threaded, one-shot process."""
    _subreaper()
    grant = jobs.claim(service)
    if not grant:
        return {"state": "idle"}
    oid, lease = grant[:2]
    with service.job_tx(oid) as db:
        job, binding = lookup(db, oid)
        need(job["state"] == "running" and binding["lease"] == lease, 409, "FENCED")
        if meter is not None:
            issued = binding["deadline"] - grant[-1] - 3
            service.audit(db, "supervisor", "meter-claim/" + str(issued), oid)

    evidence = {}

    def run(argv, files, timeout, emit, cancelled):
        # jobs.execute has committed running -> launched for our exact grant.
        # No other dispatcher may cross that fence, including after a restart.
        until = time.monotonic() + timeout + 4
        worker = None
        try:
            need(not cancelled(), 409, "FENCED")
            with tempfile.TemporaryDirectory(dir="/tmp", prefix="vander-launch-") as scratch:
                cmd = [sys.executable, "-I", "-S", "-B", "-c", _RUN,
                       str(Path(__file__).resolve().parents[1]), scratch]
                if meter is not None:
                    import resource
                    from . import intervals
                    before = resource.getrusage(resource.RUSAGE_CHILDREN)
                    started = time.time_ns()
                    tick = time.monotonic_ns()
                with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      env={"PATH": "/usr/bin"}, close_fds=True) as worker:
                    try:
                        stats = _exchange(worker, (argv, files, timeout), until - 1, emit, cancelled)
                        worker.wait(timeout=1)
                    except Exception:
                        worker.kill()
                        worker.wait(timeout=1)
                        stats = None
                    finally:
                        try:
                            worker.stdin.close()
                        except BrokenPipeError:
                            pass
                adopted = _drain(until)
            evidence.update(exit=worker.returncode, adopted=adopted)
            need(worker.returncode in (0, 65) and
                 (worker.returncode == 65 or stats is not None), 503, "WORKER_DISAPPEARED")
            if meter is not None and worker.returncode == 0:
                # One supervisor, one launch. Include the isolated runner and all
                # waited descendants. Ignore the worker's CPU, RSS and wall fields.
                elapsed = (time.monotonic_ns() - tick) // 1000
                ended = time.time_ns()
                after = resource.getrusage(resource.RUSAGE_CHILDREN)
                need(before.ru_maxrss == 0, 409, "SUPERVISOR_REUSED")
                stats = dict(cpu_us=round(1e6 * (after.ru_utime + after.ru_stime
                                                - before.ru_utime - before.ru_stime)),
                             peak_kib=after.ru_maxrss, wall_us=elapsed, exit_code=stats["exit_code"])
                storage = sum(len(text.encode()) for text in files.values())
                path, root, signer = meter
                evidence["checkpoint"] = intervals.append(path, root, signer, dict(binding, issued=issued), stats, storage,
                    started, ended, Path("/proc/sys/kernel/random/boot_id").read_text().strip())
        except Exception:
            if worker is None:
                # Our launch transaction committed, but no runner was started.
                evidence.update(exit=None, adopted=_drain(until))
            # Never let the ordinary runner-error handler release an uncertain hold.
            try:
                with service.job_tx(oid) as db:
                    jobs.quarantine(service, db, oid)
            except Exception as error:
                raise SystemExit("witness could not quarantine") from error
            raise
        if worker.returncode == 65:
            raise ValueError("Invalid workload")
        return stats

    jobs.execute(service, claimed=grant, runner=run)
    with service.job_tx(oid) as db:
        job, current = lookup(db, oid)
        need(current == binding, 409, "FENCED")
        result = dict(operation=oid, state=job["state"], **evidence)
    if job["state"] not in ("launched", "stopping", "quarantine") or not evidence:
        return result

    # A lost worker can be detected before expiry. Wait for the lower bound
    # required by Recovery.accept, without treating elapsed time as evidence.
    delay = binding["deadline"] - time.time()
    if delay > 0:
        time.sleep(delay)
    with service.job_tx(oid) as db:
        job, current = lookup(db, oid)
        need(current == binding, 409, "FENCED")
        need(_drain(time.monotonic()) == 0, 503, "SCOPE_CHANGED")
        observed = int(time.time())
        need(observed >= binding["deadline"], 409, "CLOCK")
        jobs.quarantine(service, db, oid)
        job, current = lookup(db, oid)
        need(current == binding and job["state"] == "quarantine"
             and job["reason"] == "STOP_UNCONFIRMED", 409, "FENCED")
        result["state"] = "quarantine"
        result["proof"] = _record(db, key, binding, observed)
    return result


def _record(db, key, binding, observed):
    signature = key.sign(message(binding, observed)).hex()
    event = uid()
    db.execute("INSERT INTO audit VALUES(?,?,?,?,?)",
               (event, observed, "ed25519/" + signature, "witness-empty", binding["operation"]))
    db.execute("INSERT INTO outbox(event) VALUES(?)", (event,))
    return dict(observed_at=observed, signature=signature)


def recover_proof(service, key, oid):
    """Reopen a sealed scope only while its exact launch remains fenced."""
    with service.job_tx(oid) as db:
        job, binding = lookup(db, oid)
        need(job["state"] == "quarantine" and job["reason"] == "STOP_UNCONFIRMED",
             409, "NOT_QUARANTINED")
        row = db.execute("""SELECT happened,actor FROM audit WHERE resource=?
                         AND action='witness-empty' ORDER BY happened DESC LIMIT 1""", (oid,)).fetchone()
        need(row and row["actor"].startswith("ed25519/"), 409, "NO_WITNESS")
        signature = row["actor"].removeprefix("ed25519/")
        observed = row["happened"]
        key.public_key().verify(bytes.fromhex(signature), message(binding, observed))
        now = int(time.time())
        need(binding["deadline"] <= observed <= now, 409, "CLOCK")
        if now >= observed + 30:
            return _record(db, key, binding, now)
        return dict(observed_at=observed, signature=signature)


def main():
    # Trusted operator pipe, never a worker-provided path, binding or PID.
    config = json.load(sys.stdin)
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(config["key"]))
    service = Service(config["database"], uid(), mode="linux-dev", bootstrap=False)
    if "recover" in config:
        print(json.dumps(recover_proof(service, key, config["recover"])))
        return
    if "claimant" in config:
        from .dispatch import Dispatcher
        Dispatcher(service, config["claimant"])
    meter = None
    if "meter" in config:
        profile = config["meter"]
        signer = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(profile["key"]))
        need(signer.private_bytes_raw() != key.private_bytes_raw(), 403, "SEPARATE_KEY")
        meter = profile["path"], bytes.fromhex(profile["root"]), signer
    print(json.dumps(dispatch(service, key, meter)))


if __name__ == "__main__":
    main()
