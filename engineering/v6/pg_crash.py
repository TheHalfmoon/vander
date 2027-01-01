"""Disposable PG18 process-loss and sealed project access drill. See isolation.md."""
from contextlib import contextmanager
import http.client
from http.server import HTTPServer
import json
import multiprocessing
import os
import signal
import sys
import unittest

import psycopg
from psycopg import sql

from pg_cutover import ROOT, fixture

sys.path.insert(0, str(ROOT))
from control import migration, operator, team
from control.__main__ import Server
from control.policy import Limits
from control.service import Service
from control.store import Problem, uid

NOW = 1800000000
LIMITS = Limits(retention=60)
CASE = unittest.TestCase()


class Controller(Service):
    phase = None

    @contextmanager
    def tx(self, init=False, shared=False):
        with super().tx(init, shared) as db:
            yield db
            if shared and self.phase == "before":
                os.kill(os.getpid(), signal.SIGKILL)
        if shared and self.phase == "after":
            os.kill(os.getpid(), signal.SIGKILL)


class SingleRequest(Server):
    # Run the real handler synchronously without background workers.
    process_request = HTTPServer.process_request


def serve(pipe, dsn, owner, phase):
    service = Controller(dsn, owner, mode="linux-dev", bootstrap=False, clock=lambda: NOW, limits=LIMITS)
    service.phase = phase
    with SingleRequest(service) as server:
        pipe.send(server.server_port)
        server.timeout = 10
        server.handle_request()


def post(dsn, owner, phase, request):
    ctx = multiprocessing.get_context("spawn")
    recv, send = ctx.Pipe(duplex=False)
    child = ctx.Process(target=serve, args=(send, dsn, owner, phase))
    child.start()
    send.close()
    try:
        with recv:
            assert recv.poll(15)
            conn = http.client.HTTPConnection("127.0.0.1", recv.recv(), timeout=10)
        try:
            method, path, token, payload, key = request
            conn.request(method, path, json.dumps(payload), {
                "Content-Type": "application/json", "Authorization": "Bearer " + token,
                "Idempotency-Key": key})
            result = None
            if phase:
                with CASE.assertRaises(http.client.RemoteDisconnected):
                    conn.getresponse()
            else:
                response = conn.getresponse()
                assert response.status == 202
                result = json.loads(response.read())
        finally:
            conn.close()
        child.join(10)
        assert child.exitcode == (-signal.SIGKILL if phase else 0)
        return result
    finally:
        if child.is_alive():
            child.kill()
            child.join()


def inspect_create(admin, task, actor, key, present):
    with psycopg.connect(admin.path) as db:
        db.execute("SELECT pg_advisory_xact_lock(80731429)")
        def rows(query, *params):
            return db.execute(query, params).fetchall()

        receipts = rows("SELECT status,result FROM requests WHERE actor=%s AND request_key=%s", actor, key)
        boxes = rows("SELECT id FROM boxes WHERE task=%s", task)
        ops = rows("SELECT o.id,o.box FROM operations o JOIN boxes b ON b.id=o.box WHERE b.task=%s", task)
        holds = rows("""SELECT m.box,m.delta_hold FROM movements m JOIN boxes b ON b.id=m.box
                        WHERE b.task=%s""", task)
        events = rows("""SELECT a.resource,o.event FROM audit a LEFT JOIN outbox o ON o.event=a.id
                         WHERE a.actor=%s AND a.action='POST sandboxes'""", actor)
        assert rows("SELECT held FROM budgets WHERE id=%s", "task/"+task) == [(admin.hold if present else 0,)]
        if not present:
            assert not any((receipts, boxes, ops, holds, events))
            return None
        (status, raw), = receipts
        ticket = json.loads(raw)
        bid, oid = ticket["resource"], ticket["id"]
        assert status == 202 and boxes == [(bid,)] and ops == [(oid, bid)]
        assert holds == [(bid, admin.hold)]
        assert rows("SELECT held FROM budgets WHERE id=%s", "box/"+bid) == [(admin.hold,)]
        (resource, event), = events
        assert resource == oid and event
        return ticket, event


def check_scope(admin, records):
    with psycopg.connect(admin.path) as db:
        migration.check(db, migration.EXPANDED)
        assert db.execute("SELECT count(*) FROM tenant_cutover_v1").fetchone() == (2,)
        history = db.execute("SELECT * FROM tenant_cutover_v1 ORDER BY 1").fetchall()
        up = (migration.SQL/"002_scope.sql").read_text()
        with CASE.assertRaises(psycopg.errors.ObjectNotInPrerequisiteState), db.transaction():
            db.execute("ALTER TABLE tasks ENABLE ROW LEVEL SECURITY")
            db.execute(up)
        db.execute(up)
        left, right = records.values()
        for query, params in [
            ("UPDATE boxes SET parent=%s WHERE id=%s", (left["bid"], right["bid"])),
            ("UPDATE jobs SET box=%s,state='failed' WHERE id=%s", (left["bid"], right["job"]))]:
            with CASE.assertRaises(psycopg.errors.ForeignKeyViolation), db.transaction():
                db.execute(query, params)

    logins = {}
    for project in records:
        for profile in ("reader", "worker"):
            user, password = project + "_" + profile, uid()
            logins[user] = password
            with psycopg.connect(admin.path) as db:
                db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE {}").format(
                    sql.Identifier(user), sql.Literal(password), sql.Identifier("vander_project_"+profile)))
                db.execute("INSERT INTO project_login VALUES (%s,%s)", (user, project))
    for project, record in records.items():
        for profile in ("reader", "worker"):
            user = project + "_" + profile
            password = logins[user]
            with psycopg.connect(admin.path, user=user, password=password, autocommit=True) as db:
                assert db.execute("SELECT session_user").fetchone() == (user,)
                other = next(p for p in records if p != project)
                db.execute("SELECT set_config('app.project',%s,false)", (other,))
                db.execute(sql.SQL("SET ROLE {}").format(sql.Identifier("vander_project_"+profile)))
                assert db.execute("SELECT project FROM project_login").fetchall() == [(project,)]
                assert db.execute("SELECT id FROM tasks").fetchall() == [(record["task"],)]
                assert db.execute("SELECT id FROM boxes").fetchall() == [(record["bid"],)]
                assert set(db.execute("SELECT id FROM operations")) == {(record["op"],), (record["job"],)}
                denied = ["SELECT digest FROM credentials", "SELECT * FROM requests", "SELECT * FROM audit",
                          "SELECT * FROM files", "SELECT frames FROM operations", "DELETE FROM project_login",
                          "UPDATE jobs SET state='running'", "ALTER TABLE boxes DISABLE ROW LEVEL SECURITY",
                          "SET ROLE vander_service", "SET ROLE " + other + "_" + profile]
                if profile == "worker":
                    assert db.execute("SELECT id FROM credentials").fetchall() == [(record["actor"],)]
                    assert db.execute("SELECT id,box FROM jobs WHERE payload IS NOT NULL").fetchall() == [
                        (record["job"], record["bid"])]
                else:
                    denied += ["SELECT payload FROM jobs", "SELECT id FROM credentials"]
                for statement in denied:
                    with CASE.assertRaises(psycopg.errors.InsufficientPrivilege):
                        db.execute(statement)
                db.execute("SET row_security=off")
                with CASE.assertRaises(psycopg.errors.InsufficientPrivilege):
                    db.execute("SELECT id FROM boxes")


    with psycopg.connect(admin.path) as db:
        down = (migration.SQL/"002_down.sql").read_text()
        with CASE.assertRaises(psycopg.errors.ObjectInUse), db.transaction():
            db.execute(down)
        assert db.execute("SELECT count(*) FROM project_login").fetchone() == (4,)
        for user in logins:
            db.execute("DELETE FROM project_login WHERE principal=%s", (user,))
            db.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(user)))
        db.execute(down)
    with psycopg.connect(admin.path) as db:
        migration.check(db, migration.EXPANDED)
        assert db.execute("SELECT * FROM tenant_cutover_v1 ORDER BY 1").fetchall() == history
        assert db.execute("SELECT to_regclass('project_login')").fetchone() == (None,)


def retire(admin, records):
    admin.clock = lambda: NOW + 300 + LIMITS.retention
    admin.sweep()
    assert operator.retire(admin) == {"retired": 0}
    for record in records.values():
        assert admin.request(*record["request"])[1]["id"] == record["op"]
    admin.clock = lambda: NOW + 301 + LIMITS.retention
    assert operator.retire(admin) == {"retired": 4}
    assert operator.retire(admin) == {"retired": 0}
    for record in records.values():
        method, path, token, body, key = record["request"]
        with CASE.assertRaisesRegex(Problem, "GONE") as gone:
            admin.request(*record["request"])
        assert gone.exception.status == 410
        with CASE.assertRaisesRegex(Problem, "CONFLICT") as changed:
            admin.request(method, path, token, dict(body, ttl_s=301), key)
        assert changed.exception.status == 409
    with psycopg.connect(admin.path) as db:
        assert db.execute("SELECT count(*) FROM boxes").fetchone() == (2,)
        assert db.execute("SELECT sum(held) FROM budgets").fetchone() == (0,)


def main():
    admin, urls = fixture()
    admin.limits = LIMITS
    admin.clock = lambda: NOW
    records = {}
    for project in ("before", "after"):
        task = project + "-task"
        operator.provision(admin, task, project, project+"-agent", "company", 5000)
        team.assign(admin, project, "alice", "developer")
        credential = team.issue(admin, project, "alice", task, uid())
        request = ("POST", "/v1/sandboxes", credential["token"], dict(
            task=task, ttl_s=300, budget_u=500, template="python-v1"), uid())
        records[project] = dict(task=task, actor=credential["id"], request=request)
    assert migration.migrate(urls["migrate6"])
    client = urls["client6"]
    migration.preflight(client)
    for phase, record in records.items():
        request = record["request"]
        args = admin, record["task"], record["actor"], request[-1]
        post(client, admin.owner, phase, request)
        original = inspect_create(*args, phase == "after")
        ticket = post(client, admin.owner, None, request)
        persisted = inspect_create(*args, True)
        assert ticket == persisted[0] and (original is None or original == persisted)
        assert post(client, admin.owner, None, request) == ticket
        assert inspect_create(*args, True) == persisted
        bid = ticket["resource"]
        job = admin.request("POST", "/v1/sandboxes/"+bid+"/commands", request[2],
                            dict(argv=["pwd"], timeout_s=2), uid(), '"1"')[1]
        record.update(bid=bid, op=ticket["id"], job=job["id"])
    check_scope(admin, records)
    migration.preflight(client)
    for record in records.values():
        assert post(client, admin.owner, None, record["request"])["id"] == record["op"]
    retire(admin, records)
    print(json.dumps(dict(sigkill=["before", "after"], boxes=2, create_events=2,
                          project_readers=2, project_workers=2, scope_reversed=True, retired=4)))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    main()
