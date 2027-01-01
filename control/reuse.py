"""Opt-in single PostgreSQL connection per serialized development cell."""
from contextlib import contextmanager
from threading import Lock
from .service import Service
from .store import Pg,need

class SerialPostgres(Service):
    def __init__(self,path,*args,**kwargs):
        need(str(path).startswith(('postgresql://','postgres://')),400,'PG_REQUIRED')
        self.guard=Lock()
        self.conn=None
        self.closed=False
        self.starting=True
        super().__init__(path,*args,**kwargs)
        self.starting=False

    def close(self):
        with self.guard:
            self.closed=True
            if self.conn is not None:
                self.conn.close()
                self.conn=None

    @contextmanager
    def transaction(self,init):
        if self.starting:
            with super().transaction(init) as db:
                yield db
            return
        import psycopg
        from psycopg.rows import dict_row
        need(not init and self.guard.acquire(timeout=8),503,'BUSY')
        try:
            need(not self.closed,503,'CLOSED')
            if self.conn is None or self.conn.closed:
                self.conn=psycopg.connect(self.path,row_factory=dict_row,connect_timeout=5,
                                          autocommit=True,prepare_threshold=None)
            with self.conn.transaction():
                self.conn.execute("SET LOCAL statement_timeout='5s'")
                self.conn.execute('SELECT pg_advisory_xact_lock(80731429)')
                yield Pg(self.conn)
        except BaseException:
            # Ambiguous commits must be reconciled via the original idempotency key.
            if self.conn is not None:
                self.conn.close()
                self.conn=None
            raise
        finally:
            self.guard.release()
