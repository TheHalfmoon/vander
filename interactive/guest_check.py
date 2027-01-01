"""Live offline Firecracker integration check in a fresh delegated user scope."""
from http.client import HTTPConnection
from contextlib import closing
from pathlib import Path
import tempfile
import json
import secrets
import sys
import threading

from .guest import serve
from .recording import Recording


def check(assets):
    if not __debug__:
        raise RuntimeError("assertions required")
    owner = secrets.token_urlsafe(32)
    stop, recovered = threading.Event(), threading.Event()
    workers, errors, threads = [], [], []

    def boot(process):
        workers.append(process)
        if len(workers) == 2:
            recovered.set()

    def exercise(url):
        def post(path, key, expected=200, version="v2"):
            conn = HTTPConnection(url[7:], timeout=4)
            try:
                conn.request("POST", "/"+path, b"", {"Origin": url, "Authorization": "Bearer "+key,
                                                     "X-Version": version})
                response = conn.getresponse()
                assert response.status == expected, (path, response.status, expected)
                return response.read()
            finally:
                conn.close()

        def join(mode):
            grant = post(mode, owner).decode()
            handle = post("join", grant).decode()
            post("join", grant, 403)
            return handle

        try:
            post("control", secrets.token_urlsafe(32), 403)
            view = join("invite")
            first = post("frame", view)
            assert first.startswith(b"\x89PNG")
            post("input", view, 403)
            control = join("control")
            post("frame", view, 403)
            post("input", control, 400, "/bad")
            post("input", control, 204)
            changed = post("frame", control)
            assert first != changed
            recorder = join("persist")
            post("input", recorder, 403)
            post("record", recorder, 204)
            assert post("capture", recorder) == changed
            post("pause", recorder, 204)
            assert post("playback", recorder) == changed
            assert changed not in db.read_bytes()
            post("revoke", owner, 204)
            post("playback", recorder, 403)
            assert archive.db.execute("SELECT count(*) FROM frames").fetchone() == (0,)
            events = [x[2] for x in archive.history("lab", "owner")]
            assert events == ["consent", "recording", "paused", "playback", "revoke"]
            print("guest recording", events)
            control = join("control")
            post("record", control, 403)
            post("persist", owner, 403)
            control = join("control")
            workers[0].kill()
            assert recovered.wait(14)
            post("input", control, 403)
            post("persist", owner, 403)
            fresh = join("invite")
            assert post("frame", fresh) == changed
            post("revoke", owner, 204)
            post("frame", fresh, 403)
            report = json.loads(post("audit", owner))
            assert {"input", "close", "recovered", "revoke"} <= {x[2] for x in report["events"]}
            assert report["desktop"]["edits"] == 1
            assert report["desktop"]["recoveries"] == 1 and report["desktop"]["cpu_us"] > 0
            final = join("control")
            for _ in range(31):
                post("input", final, 204)
            post("input", final, 403)
            assert json.loads(post("audit", owner))["desktop"]["edits"] == 32
            print(report["desktop"])
        except BaseException as exc:
            errors.append(exc)
        finally:
            stop.set()

    def ready(url):
        threads.append(threading.Thread(target=exercise, args=(url,)))
        threads[0].start()

    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        db = Path(folder) / "recording.sqlite"
        with closing(Recording(db, secrets.token_bytes(32), "lab", "owner", "guest")) as archive:
            serve(assets, owner, ready, stop, archive=archive, on_boot=boot)
            assert threads
            threads[0].join()
    if errors:
        raise errors[0]
    assert len(workers) == 2 and all(worker.poll() is not None for worker in workers)


if __name__ == "__main__":
    check(sys.argv[1])
