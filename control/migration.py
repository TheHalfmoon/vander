"""Offline PG18 cutover. Use a dedicated database with no concurrent administrative DDL."""
import hashlib
import json
from pathlib import Path

SQL = Path(__file__).with_name("migrations")
BASE = "f1463310b21224096c07871f34ddd28dccff1ae881166cd4b5fb78d9707830fd"
EXPANDED = "5a441015313b2c1419fc4a878b406c352857bcf91dc289fb887757f758c3e0e1"


class Incompatible(RuntimeError):
    pass


def signature(db):
    # Include physical column order (V3 uses positional INSERT), checks, partial
    # indexes, defaults, view definitions and unexpected triggers. Exclude OIDs.
    rows = db.execute("""
        SELECT c.relname, c.relkind::text, c.relrowsecurity, c.relpersistence::text,
          CASE WHEN c.relkind='v' THEN pg_get_viewdef(c.oid) END,
          CASE WHEN c.relkind='i' THEN pg_get_indexdef(c.oid) END,
          ARRAY(SELECT json_build_array(a.attname, format_type(a.atttypid,a.atttypmod),
                   a.attnotnull, a.attgenerated, a.attidentity, a.attcollation::regcollation::text,
                   pg_get_expr(d.adbin,d.adrelid))::text
                FROM pg_attribute a LEFT JOIN pg_attrdef d
                  ON d.adrelid=a.attrelid AND d.adnum=a.attnum
                WHERE a.attrelid=c.oid AND a.attnum>0 ORDER BY a.attnum),
          ARRAY(SELECT pg_get_constraintdef(k.oid) FROM pg_constraint k
                WHERE k.conrelid=c.oid ORDER BY pg_get_constraintdef(k.oid) COLLATE "C"),
          ARRAY(SELECT json_build_array(t.tgenabled,pg_get_triggerdef(t.oid),
                                        pg_get_functiondef(t.tgfoid))::text FROM pg_trigger t
                WHERE t.tgrelid=c.oid AND NOT t.tgisinternal ORDER BY t.tgname COLLATE "C")
        FROM pg_class c WHERE c.relnamespace='public'::regnamespace
        ORDER BY c.relname COLLATE "C"
    """).fetchall()
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def check(db, expected):
    if db.info.server_version // 10000 != 18 or signature(db) != expected:
        raise Incompatible("unrecognized PG18 control schema")


def preflight(dsn, *, previous=False):
    """Verify reader shape and access before starting an offline reader."""
    import psycopg
    with psycopg.connect(dsn, connect_timeout=5) as db:
        db.execute("SET LOCAL search_path=pg_catalog,public,pg_temp")
        db.execute("SET LOCAL lock_timeout='5s'")
        db.execute("SELECT pg_advisory_xact_lock_shared(80731429)")
        check(db, BASE if previous else EXPANDED)
        if not previous:
            db.execute("SELECT * FROM tenant_cutover_v1 LIMIT 0")


def migrate(dsn, *, rollback=False):
    import psycopg
    source, target = (EXPANDED, BASE) if rollback else (BASE, EXPANDED)
    with psycopg.connect(dsn, connect_timeout=5) as db:
        db.execute("SET LOCAL search_path=pg_catalog,public,pg_temp")
        db.execute("SET LOCAL lock_timeout='5s'")
        db.execute("SELECT pg_advisory_xact_lock(80731429)")
        if db.info.server_version // 10000 != 18:
            raise Incompatible("PG18 required")
        if rollback and db.execute("SELECT to_regnamespace('vander_identity')").fetchone()[0]:
            raise Incompatible("hosted identity requires expanded schema")
        if rollback and db.execute("SELECT to_regnamespace('vander_prepaid')").fetchone()[0]:
            raise Incompatible("prepaid grants require expanded schema")
        if rollback and db.execute("SELECT to_regnamespace('dispatch')").fetchone()[0]:
            raise Incompatible("reverse scoped dispatch before schema rollback")
        current = signature(db)
        if current == target:
            return False
        if current != source:
            raise Incompatible("unrecognized PG18 control schema")
        if db.execute("SELECT 1 FROM jobs WHERE state NOT IN ('failed','succeeded') LIMIT 1").fetchone():
            raise Incompatible("drain workers before cutover")
        if db.execute("""SELECT 1 FROM audit WHERE actor='owner' AND action='project-parent'
                      AND (resource IS NULL OR resource !~ '^[a-z0-9-]{1,48}/[a-z0-9-]{1,48}$') LIMIT 1""").fetchone():
            raise Incompatible("invalid catalog ownership")
        if db.execute("""SELECT project FROM (
                          SELECT project,org FROM tasks UNION ALL
                          SELECT split_part(resource,'/',2),split_part(resource,'/',1)
                          FROM audit WHERE actor='owner' AND action='project-parent'
                        ) t GROUP BY project HAVING count(DISTINCT org)>1 LIMIT 1""").fetchone():
            raise Incompatible("conflicting project ownership")
        db.execute((SQL / ("001_down.sql" if rollback else "001_up.sql")).read_text())
        check(db, target)
        return True
