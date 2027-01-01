"""Disposable Go acceptance server. Secrets and fault controls travel on private pipes."""
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading

from .__main__ import Server
from .service import Service
from .store import uid, day


def main(folder):
    now = [1_800_057_540]  # A minute before UTC midnight
    now[0] = now[0] // 86400 * 86400 + 86340
    owner, task, project = secrets.token_urlsafe(32), uid(), uid()
    path = Path(folder) / "cell.db"
    if os.environ.get("VANDER_GO_PG") == "18":
        import psycopg
        schema = "go_" + uid()
        with psycopg.connect("postgresql:///postgres") as db:
            if db.info.server_version // 10000 != 18:
                raise RuntimeError("requires disposable PostgreSQL 18")
            db.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(schema)))
        path = "postgresql:///postgres?options=-csearch_path%3D" + schema
    service = Service(path, owner, clock=lambda: now[0])
    with service.tx() as db:
        service.seed(db, task, project, uid(), uid(), 250)
    original = service.audit

    def fail(*_):
        raise RuntimeError("synthetic failure after reserve")

    with Server(service) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            print(json.dumps(dict(port=server.server_port, owner=owner, task=task, project=project)), flush=True)
            for line in sys.stdin:
                command = line.strip()
                if command == "fault":
                    service.audit = fail
                elif command == "recover":
                    service.audit = original
                elif command == "midnight":
                    now[0] += 60
                elif command == "refund":
                    with service.tx() as db:
                        rows = db.execute("SELECT id FROM boxes WHERE task=?", (task,)).fetchall()
                        if len(rows) != 1:
                            raise RuntimeError("unexpected sandbox count")
                        service.refund(db, rows[0]["id"], day(now[0]-60), 5, task)
                else:
                    raise ValueError("unknown fixture command")
                print('"ok"', flush=True)
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        main(folder)
