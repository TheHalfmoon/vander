"""Run under pg_virtualenv only. See pg.md for the pinned archive preparation."""
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
PIN = "a4f0fc1d814799393380e64e95485371cbef0f3f"


def verify(previous):
    files = subprocess.check_output(
        ["git", "ls-tree", "-r", PIN, "control", "docs/vander/api.json"], cwd=ROOT
    ).decode().splitlines()
    expected = {line.split("\t")[1]: line.split()[2] for line in files}
    assert set(expected) == {"docs/vander/api.json"} | {
        p.relative_to(previous).as_posix() for p in (previous/"control").rglob("*") if p.is_file()}
    for name, oid in expected.items():
        raw = (previous/name).read_bytes()
        assert hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest() == oid


def drain(previous):
    sys.path.insert(0, str(previous))
    from control import operator
    assert Path(operator.__file__).resolve() == previous/"control/operator.py"
    p = json.load(sys.stdin)
    reader = operator.Service(p["dsn"], p["owner"], mode="linux-dev",
                              bootstrap=False, clock=lambda: p["now"])
    for _ in range(100):
        if not operator.notify(reader, p["port"], p["secret"]):
            return
    raise AssertionError("outbox failed to drain")


def fixture():
    from control.store import BASE, uid
    from control.service import Service
    cluster = Path(os.environ["PG_CLUSTER_CONF_ROOT"]) / "18/regress"
    assert os.environ["PGHOST"] == "localhost" and os.environ["PGPORT"]
    assert (cluster / ".by_pg_virtualenv").is_file()
    name = "cutover_" + uid()
    with psycopg.connect("dbname=postgres", autocommit=True) as db:
        assert db.info.server_version // 10000 == 18
        assert Path(db.execute("SHOW config_file").fetchone()[0]).parent.resolve() == cluster.resolve()
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    url = "postgresql:///" + name
    owner = uid()
    admin = Service(url, owner, mode="linux-dev")
    urls = {}
    with psycopg.connect(url, autocommit=True) as db:
        db.execute((BASE/"roles.sql").read_text())
        for user in ("client6", "migrate6", "dispatch6"):
            password = uid()
            db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(user), sql.Literal(password)))
            urls[user] = f"postgresql://{user}:{password}@localhost:{os.environ['PGPORT']}/{name}"
        db.execute("GRANT vander_service TO client6")
        db.execute("GRANT CREATE ON SCHEMA public TO migrate6")
        db.execute("ALTER TABLE tasks OWNER TO migrate6")
        db.execute("GRANT SELECT(id,task,scopes,revoked,expires) ON credentials TO migrate6")
        db.execute("GRANT SELECT(state) ON jobs TO migrate6")
        db.execute("GRANT SELECT(actor,action,resource) ON audit TO migrate6")
        db.execute("GRANT SELECT ON settings,profile,outbox,audit,deliveries TO dispatch6")
        db.execute("GRANT INSERT,DELETE ON deliveries TO dispatch6")
        db.execute("GRANT UPDATE(delivered) ON outbox TO dispatch6")
    return admin, urls


def permissions(url, forbidden):
    with psycopg.connect(url, autocommit=True) as db:
        assert not db.execute("""SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls
                                 FROM pg_roles WHERE rolname=current_user""").fetchone()[0]
        for statement in forbidden:
            with unittest.TestCase().assertRaises(psycopg.errors.InsufficientPrivilege):
                db.execute(statement)


def rollback_reader(previous, dsn, owner, now, expected, held):
    events, secret = [], os.urandom(24).hex()

    class Sink(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            assert self.path == "/v1/audit"
            assert hmac.compare_digest(self.headers["X-Vander-Signature"],
                                       hmac.digest(secret.encode(), body, "sha256").hex())
            events.append(json.loads(body)["id"])
            self.send_response(204)
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Sink) as http:
        thread = threading.Thread(target=http.serve_forever)
        thread.start()
        try:
            env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
            for clock, wanted in ((now, expected - {held}), (now + 61, expected)):
                params = dict(dsn=dsn, owner=owner, now=clock, secret=secret, port=http.server_port)
                subprocess.run([sys.executable, "-B", __file__, "reader", str(previous)],
                               input=json.dumps(params), text=True, timeout=45, check=True, env=env)
                assert set(events) == wanted and len(events) == len(wanted)
        finally:
            http.shutdown()
            thread.join()


def main(previous):
    sys.path.insert(0, str(ROOT))
    from control import jobs, migration, team
    from control.operator import provision
    from control.reuse import SerialPostgres
    from control.service import Service
    from control.store import uid, Problem
    from control.test_replica import verify_rotation

    case = unittest.TestCase()
    admin, urls = fixture()
    client, upgrade, dispatch = (urls[k] for k in ("client6", "migrate6", "dispatch6"))
    now = 1800000000
    opts = dict(mode="linux-dev", bootstrap=False, clock=lambda: now)
    live = Service(client, admin.owner, **opts)
    peer = SerialPostgres(client, admin.owner, **opts)
    verify_rotation(case, live, peer)
    peer.close()
    admin.clock = lambda: now
    provision(admin, "work", "tenant", "worker", "company", 5000)
    live.request("POST", "/v1/projects", live.owner,
                 dict(org="company", project="reserved", cap_u=1000), uid())
    team.assign(admin, "tenant", "alice", "observer")
    observer = team.issue(admin, "tenant", "alice", "work", uid())
    team.assign(admin, "tenant", "alice", "developer")
    token = team.issue(admin, "tenant", "alice", "work", uid())["token"]
    create = ("POST", "/v1/sandboxes", token, dict(
        task="work", ttl_s=300, budget_u=500, template="python-v1"), uid())
    ticket = live.request(*create)[1]
    box = "/v1/sandboxes/" + ticket["resource"]
    op = live.request("POST", box + "/commands", token, dict(
        argv=["pwd"], timeout_s=2), uid(), '"1"')[1]["id"]
    claim = jobs.claim(live)
    assert claim[0] == op
    with case.assertRaisesRegex(migration.Incompatible, "drain"):
        migration.migrate(upgrade)
    now += 10
    live.sweep()
    with psycopg.connect(admin.path, autocommit=True) as db:
        db.execute("ALTER TABLE deliveries ALTER COLUMN deadline TYPE integer")
        with case.assertRaisesRegex(migration.Incompatible, "unrecognized"):
            migration.preflight(client, previous=True)
        with case.assertRaisesRegex(migration.Incompatible, "unrecognized"):
            migration.migrate(upgrade)
        assert db.execute("SELECT to_regclass('tenant_cutover_v1')").fetchone() == (None,)
        db.execute("ALTER TABLE deliveries ALTER COLUMN deadline TYPE bigint")
        db.execute("INSERT INTO tasks VALUES ('bad','tenant','a','foreign')")
        with case.assertRaisesRegex(migration.Incompatible, "conflicting"):
            migration.migrate(upgrade)
        db.execute("DELETE FROM tasks WHERE id='bad'")
        expected = {r[0] for r in db.execute("SELECT event FROM outbox WHERE delivered=0")}
        held, lease = min(expected), uid()
        db.execute("INSERT INTO deliveries VALUES (%s,%s,%s)", (held, lease, now+60))
        historical = db.execute("""SELECT c.id,c.task,t.project,t.org,c.scopes,c.revoked,c.expires
                                   FROM credentials c JOIN tasks t ON c.task=t.id ORDER BY c.id""").fetchall()
    with patch.object(migration, "EXPANDED", "incorrect"):
        with case.assertRaises(migration.Incompatible):
            migration.migrate(upgrade)
    assert migration.migrate(upgrade) and not migration.migrate(upgrade)
    migration.preflight(client)
    with case.assertRaises(psycopg.errors.InsufficientPrivilege):
        migration.preflight(dispatch)
    permissions(client, ["DELETE FROM journal", "UPDATE budgets SET cap=1", "DELETE FROM deliveries",
                         "UPDATE audit SET resource=NULL", "CREATE TABLE public.bad(i int)",
                         "DELETE FROM tenant_cutover_v1", "UPDATE tasks SET org='foreign'",
                         "UPDATE project_org_v1 SET org='foreign'", "DELETE FROM project_org_v1",
                         "ALTER TABLE tasks DISABLE TRIGGER project_owner_v1"])
    permissions(upgrade, ["UPDATE credentials SET revoked=0", "DELETE FROM deliveries",
                          "SELECT digest FROM credentials"])
    permissions(dispatch, ["INSERT INTO boxes DEFAULT VALUES", "SELECT * FROM credentials"])
    with psycopg.connect(client) as db:
        live.request("POST", "/v1/projects", live.owner,
                     dict(org="company", project="later", cap_u=1000), uid())
        db.execute("INSERT INTO tasks VALUES ('other','tenant','b','company')")
        db.execute("INSERT INTO tasks VALUES ('first','fresh','c','fresh-org')")
        db.execute("INSERT INTO tasks VALUES ('first','skipped','c','foreign') ON CONFLICT DO NOTHING")
        db.execute("INSERT INTO tasks VALUES ('second','skipped','d','company')")
        for project in ("tenant", "fresh", "reserved", "later"):
            with case.assertRaises(psycopg.errors.ForeignKeyViolation), db.transaction():
                db.execute("INSERT INTO tasks VALUES ('bad',%s,'bad','foreign')", (project,))
                db.execute("SET CONSTRAINTS task_owner_v1 IMMEDIATE")
        assert db.execute("SELECT * FROM tenant_cutover_v1 ORDER BY credential").fetchall() == historical
        assert db.execute("SELECT * FROM deliveries").fetchall() == [(held, lease, now+60)]
        assert db.execute("SELECT count(*) FROM boxes").fetchone() == (1,)
    assert live.request(*create)[1] == ticket
    with case.assertRaisesRegex(Problem, "AUTH"):
        live.request("GET", box, observer["token"])
    with patch.object(jobs, "claim", return_value=claim), patch("runner.worker.run") as run:
        assert jobs.execute(live)
        run.assert_not_called()
    with live.tx() as db:
        assert db.execute("SELECT reason FROM jobs WHERE id=?", (op,)).fetchone()["reason"] == "LEASE_EXPIRED"
        assert not db.execute("SELECT 1 FROM samples").fetchone()
    with psycopg.connect(client) as db:
        expected = {r[0] for r in db.execute("SELECT event FROM outbox WHERE delivered=0")}
    rollback_reader(previous, dispatch, admin.owner, now, expected, held)
    assert migration.migrate(upgrade, rollback=True)
    assert not migration.migrate(upgrade, rollback=True)
    migration.preflight(client, previous=True)
    resumed = Service(client, admin.owner, **opts)
    assert resumed.request(*create)[1] == ticket
    with psycopg.connect(client) as db:
        assert db.execute("""SELECT c.id,c.task,t.project,t.org,c.scopes,c.revoked,c.expires
                             FROM credentials c JOIN tasks t ON c.task=t.id ORDER BY c.id""").fetchall() == historical
        assert db.execute("SELECT to_regclass('tenant_cutover_v1')").fetchone() == (None,)
    resumed.request("DELETE", box, token, key=uid())
    with resumed.tx() as db:
        assert db.execute("SELECT count(*) n FROM boxes").fetchone()["n"] == 1
        assert resumed.budget(db, "task/work")["held"] == 0
        assert not db.execute("SELECT 1 FROM deliveries").fetchone()
        assert {r["event"] for r in db.execute("SELECT event FROM outbox WHERE delivered=1")} == expected
    print(json.dumps(dict(tenants=2, credentials=len(historical), stale_spawns=0,
                          delivered=len(expected), boxes=1, held_u=0)))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    previous = Path(sys.argv[-1]).resolve(strict=True)
    verify(previous)
    if len(sys.argv) == 3 and sys.argv[1] == "reader":
        drain(previous)
    else:
        main(previous)
