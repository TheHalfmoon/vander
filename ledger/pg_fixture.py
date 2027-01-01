"""Private test-only transport for a single caller-owned psycopg transaction."""
import json
import os
from pathlib import Path
import re
import sys

import psycopg
from psycopg import sql

from control.service import Service
from control.store import uid


def main(schema, init):
    cluster = Path(os.environ["PG_CLUSTER_CONF_ROOT"]) / "18/regress"
    if (not re.fullmatch("cap_[0-9a-f]{32}", schema) or os.environ.get("PGHOST") != "localhost"
            or not (cluster / ".by_pg_virtualenv").is_file()):
        raise ValueError("isolated PG18 required")
    with psycopg.connect("postgresql:///postgres") as db:
        if (db.info.server_version // 10000 != 18 or
                Path(db.execute("SHOW config_file").fetchone()[0]).parent.resolve() != cluster.resolve()):
            raise ValueError("wrong cluster")
        if init:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    url = "postgresql:///postgres?options=-csearch_path%3D" + schema
    if init:
        service = Service(url, uid(), cap=250)
        with service.tx() as db:
            service.seed(db, "peer", "demo", "peer-agent", "demo-org", 250)
    with psycopg.connect(url, cursor_factory=psycopg.RawCursor) as db:
        print(json.dumps({"value": "ready"}), flush=True)
        for line in sys.stdin:
            statement, args = json.loads(line)
            try:
                if statement == "commit":
                    db.commit()
                    result = ""
                elif statement == "rollback":
                    db.rollback()
                    result = ""
                elif statement == "settle-close-refund":
                    # Exercise the unchanged accounting owner on a committed Go hold.
                    with service.tx() as cell:
                        box = cell.execute("SELECT * FROM boxes WHERE id=?", (args[0],)).fetchone()
                        day = box["hold_day"]
                        service.settle(cell, box, "usage", day)
                        current = cell.execute("SELECT * FROM boxes WHERE id=?", (args[0],)).fetchone()
                        service.stop(cell, current, True)
                        for _ in range(2):
                            service.refund(cell, box["id"], day, 5, "repeat", "usage")
                    result = "closed"
                else:
                    row = db.execute(statement, args).fetchone()
                    result = str(row[0]) if row else ""
                print(json.dumps({"value": result}), flush=True)
            except psycopg.Error as exc:
                print(json.dumps({"error": exc.sqlstate or "driver"}), flush=True)
        db.rollback()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] == "true")
