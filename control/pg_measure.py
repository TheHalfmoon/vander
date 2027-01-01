"""Only invoked by control/pg_measure.sh inside pg_virtualenv."""
import os
import unittest
import psycopg
from psycopg import sql
from .test_measured import PRICE, Measured
from .service import Service,uid
from .store import BASE

def main():
    if not __debug__ or not os.environ.get('PG_CLUSTER_CONF_ROOT') or not os.environ.get('PGPORT'):
        raise RuntimeError('Require pg_virtualenv')
    dbname='vander_'+uid()
    password=uid()
    with psycopg.connect('dbname=postgres',autocommit=True) as db:
        db.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname)))
    url='postgresql:///'+dbname
    Service(url,uid(),prices=PRICE,mode='linux-dev')
    with psycopg.connect(url,autocommit=True) as db:
        db.execute((BASE/'roles.sql').read_text())
        db.execute(sql.SQL('CREATE ROLE vander_test LOGIN PASSWORD {} IN ROLE vander_service').format(sql.Literal(password)))
    os.environ.update(PGUSER='vander_test',PGPASSWORD=password,VANDER_MEASURE_DB=url)
    with psycopg.connect(url,autocommit=True) as db:
        assert db.execute('SELECT current_user').fetchone()[0]=='vander_test'
        for stmt in ('DELETE FROM credits','DELETE FROM movements','DELETE FROM statements','DELETE FROM journal','UPDATE budgets SET cap=100','DELETE FROM samples',
                     'UPDATE audit SET resource=NULL','CREATE TABLE public.unexpected(id int)'):
            try:
                db.execute(stmt)
            except psycopg.errors.InsufficientPrivilege:
                continue
            raise AssertionError(stmt)
    if os.environ.get('VANDER_REUSE_TEST')=='1':
        from .reuse import SerialPostgres
        cell=SerialPostgres(url,uid(),prices=PRICE,mode='linux-dev',bootstrap=False)
        try:
            cell.sweep()
            prior=cell.conn
            prior.close()
            cell.sweep()
            assert cell.conn is not prior and not cell.conn.closed
        finally:
            cell.close()
        print('PASS reconnect under restricted login')
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Measured))
    if not result.wasSuccessful() or result.skipped or result.testsRun<3:
        raise SystemExit(1)
    print('PASS restricted login and eight privilege denials')

if __name__=='__main__':
    main()
