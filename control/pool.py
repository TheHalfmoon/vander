"""Bounded psycopg_pool. No automatic retries on ambiguous writes."""
from contextlib import contextmanager
from .service import Service
from .store import Pg,need

class PooledPostgres(Service):
    def __init__(self,path,*args,pool_size=6,**kwargs):
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        need(str(path).startswith(('postgresql://','postgres://')) and
             type(pool_size) is int and 2<=pool_size<=24,400,'POOL_CONFIG')
        self.pool=None
        super().__init__(path,*args,**kwargs)
        self.pool=ConnectionPool(self.path,min_size=1,max_size=pool_size,max_waiting=32,
            kwargs=dict(autocommit=True,row_factory=dict_row,connect_timeout=5,prepare_threshold=None),
            timeout=6,open=False,check=ConnectionPool.check_connection)
        self.pool.open(wait=True,timeout=8)

    @contextmanager
    def transaction(self,init):
        if self.pool is None:
            with super().transaction(init) as db:
                yield db
            return
        need(not init,503,'NO_DDL')
        with self.pool.connection() as conn,conn.transaction():
            conn.execute("SET LOCAL statement_timeout='8s'")
            self.pg_gate(conn)
            yield Pg(conn)

    def close(self):
        self.pool.close()
