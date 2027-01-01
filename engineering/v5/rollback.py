"""W03 previous-reader drill on an isolated PG18 instance. No public server."""
import hashlib
import hmac
import json
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import os
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[2]


def main(previous):
    import psycopg
    from control.store import uid
    from control.service import Service

    # Verify both the transient cluster marker and the connected server.
    cluster = Path(os.environ.get("PG_CLUSTER_CONF_ROOT", ""))/"18/regress"
    if (os.environ.get("PGHOST") != "localhost" or not os.environ.get("PGPORT")
            or not (cluster/".by_pg_virtualenv").is_file()):
        raise RuntimeError("Run under isolated pg_virtualenv")
    schema = "undo_" + uid()
    with psycopg.connect("postgresql:///postgres") as conn:
        assert conn.info.server_version // 10000 == 18
        assert Path(conn.execute("SHOW config_file").fetchone()[0]).parent.resolve() == cluster.resolve()
        conn.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(schema)))
    dsn = "postgresql:///postgres?options=-csearch_path%3D"+schema
    owner, secret, request = uid(), uid(), uid()
    spec = dict(task="demo-task", ttl_s=60, budget_u=500, template="python-v1")
    service = Service(dsn, owner)
    token = service.request("POST", "/v1/keys", owner, dict(
        project="demo", task="demo-task", scopes=["run","read","stop"], ttl_s=1200), uid())[1]["token"]
    ticket = service.request("POST", "/v1/sandboxes", token, spec, request)[1]
    # Lose the committed response. Stop this controller without a public listener.
    assert service.request("POST", "/v1/sandboxes", token, spec, request)[1] == ticket
    service.request("DELETE", "/v1/sandboxes/"+ticket["resource"], token, key=uid())
    with service.tx() as db:
        expected = {x["event"] for x in db.execute("SELECT event FROM outbox WHERE delivered=0").fetchall()}
        assert expected and service.budget(db, "task/demo-task")["held"] == 0
        # Crash with one abandoned delivery claim, now expired.
        db.execute("INSERT INTO deliveries VALUES(?,?,?)", (min(expected), uid(), 1))
    del service
    events = []

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            assert self.path == "/v1/audit"
            assert hmac.compare_digest(self.headers["X-Vander-Signature"],
                                       hmac.digest(secret.encode(), raw, hashlib.sha256).hex())
            events.append(json.loads(raw)["id"])
            # The first receiver commit loses its ACK. Deduplicate by event ID.
            self.send_response(503 if len(events) == 1 else 204)
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Receiver) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            params = dict(dsn=dsn, owner=owner, port=server.server_port, secret=secret)
            subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "reader", str(previous)],
                           input=json.dumps(params), text=True, timeout=30, check=True)
        finally:
            server.shutdown()
            thread.join()
    assert set(events) == expected and len(events) == len(expected)+1 and events[0] == events[1]
    resumed = Service(dsn, owner, bootstrap=False)
    assert resumed.request("POST", "/v1/sandboxes", token, spec, request)[1] == ticket
    with resumed.tx() as db:
        assert db.execute("SELECT count(*) n FROM boxes").fetchone()["n"] == 1
        assert not db.execute("SELECT 1 FROM outbox WHERE delivered=0").fetchone()
        assert not db.execute("SELECT 1 FROM deliveries").fetchone()
        assert resumed.budget(db, "task/demo-task")["held"] == 0
    print(json.dumps(dict(boxes=1, held_u=0, delivered=len(expected), attempts=len(events), pending=0)))


def reader(previous):
    import control.operator as op
    from control.store import Problem
    assert Path(op.__file__).resolve() == previous/"control/operator.py"
    params = json.load(sys.stdin)
    s = op.Service(params["dsn"], params["owner"], bootstrap=False)
    try:
        op.notify(s, params["port"], params["secret"])
    except Problem as failure:
        assert failure.body["code"] == "RETRY"
    else:
        raise RuntimeError("negative control accepted")
    for _ in range(100):
        if not op.notify(s, params["port"], params["secret"]):
            return
    raise RuntimeError("outbox did not drain")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    previous = Path(sys.argv[-1]).resolve(strict=True)
    pin = "a4f0fc1d814799393380e64e95485371cbef0f3f"
    tree = subprocess.check_output(["git","ls-tree","-r",pin,"control"], cwd=ROOT).decode().splitlines()
    files = {entry.split("\t")[1]:entry.split()[2] for entry in tree}
    assert files and set(files) == {p.relative_to(previous).as_posix() for p in
        (previous/"control").rglob("*") if p.is_file()}
    for name, oid in files.items():
        data = (previous/name).read_bytes()
        assert hashlib.sha1(b"blob %d\0" % len(data)+data).hexdigest() == oid, name
    if len(sys.argv) == 3 and sys.argv[1] == "reader":
        sys.path.insert(0, str(previous))
        reader(previous)
    else:
        assert previous != ROOT and (previous/"control/schema.sql").read_bytes() == (ROOT/"control/schema.sql").read_bytes()
        sys.path.insert(0, str(ROOT))
        main(previous)
