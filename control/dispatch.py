"""Restricted PG18 queue claims. Only the trusted controller holds both connections."""
import json
from . import migration
from .store import need


def install(admin, *, reverse=False):
    import psycopg
    with psycopg.connect(admin) as db:
        db.execute("SET LOCAL search_path=pg_catalog,public,pg_temp")
        db.execute("SET LOCAL lock_timeout='5s'")
        db.execute("SELECT pg_advisory_xact_lock(80731429)")
        migration.check(db, migration.EXPANDED)
        need(not db.execute("SELECT 1 FROM jobs WHERE state NOT IN ('failed','succeeded')").fetchone(),
             409, 'DRAIN_REQUIRED')
        if reverse:
            need(not db.execute("SELECT 1 FROM dispatch.binding WHERE enabled").fetchone(),409,'ACTIVE_WORKER')
        name='003_down.sql' if reverse else '003_dispatch.sql'
        db.execute((migration.SQL/name).read_text('utf8'))
        migration.check(db, migration.EXPANDED)


class Dispatcher:
    def __init__(self, service, dsn):
        import psycopg
        need(service.mode=='linux-dev' and service.path.startswith(('postgresql://','postgres://')),
             403,'WRONG_BACKEND')
        migration.preflight(service.path)
        self.dsn=dsn
        with psycopg.connect(dsn,connect_timeout=5) as db:
            row=db.execute("SELECT principal,generation,seconds FROM dispatch.identity()").fetchone()
            need(row and row[0] and row[2]==service.limits.seconds,403,'WORKER_BINDING')
            self.worker,self.epoch,_=row
        with service.tx() as db:
            need(self.duration(db,'','') is None,403,'WORKER_BINDING')
        service.dispatcher=self

    def duration(self, db, operation, lease):
        return db.execute("SELECT dispatch.authorized(?,?,?::oid,?::uuid) AS duration",
                          (operation,lease,self.worker,self.epoch)).fetchone()['duration']

    def claim(self, service, wanted=None):
        import psycopg
        with psycopg.connect(self.dsn,connect_timeout=5) as conn:
            conn.execute("SET LOCAL statement_timeout='5s'")
            ticket=conn.execute("SELECT * FROM dispatch.take(%s,%s)",(self.epoch,wanted)).fetchone()
        if not ticket:
            return
        # Commit first. An ambiguous result leaves an unlaunched running job for sweep.
        operation, lease=ticket
        with service.job_tx(operation) as db:
            duration=self.duration(db,operation,lease)
            need(duration,409,'FENCED')
            j=db.execute("""UPDATE jobs SET state='running' WHERE id=? AND state='running'
                AND lease=? AND payload IS NOT NULL RETURNING box,payload""",ticket).fetchone()
            need(j,409,'FENCED')
            db.execute("UPDATE jobs SET payload=NULL WHERE id=?",(operation,))
            files={r['path']:r['content'] for r in db.execute('SELECT * FROM files WHERE box=?',(j['box'],))}
            return operation,lease,json.loads(j['payload'])['argv'],files,duration
