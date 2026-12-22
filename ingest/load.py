"""Migrate, then load orders and policies. Safe to run on every start: it never overwrites live data."""
import argparse
import json
import os
from pathlib import Path

import psycopg
from psycopg import sql

from ingest.clean import clean, report
from ingest.policies import seed

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "pack" / "orders.csv"


def migrate(conn: psycopg.Connection) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(4201)")
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, at timestamptz DEFAULT now())")
    done = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
    for f in sorted((ROOT / "migrations").glob("*.sql")):
        if f.name not in done:
            conn.execute(f.read_text())
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (f.name,))
    pw = sql.Literal(os.environ["APP_DB_PASSWORD"])
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname='support_login'").fetchone()
    conn.execute(sql.SQL("{} ROLE support_login LOGIN NOINHERIT PASSWORD {}").format(sql.SQL("ALTER" if exists else "CREATE"), pw))
    conn.execute("GRANT app_customer, app_staff, app_worker TO support_login")


def load(conn: psycopg.Connection) -> None:
    if conn.execute("SELECT 1 FROM orders LIMIT 1").fetchone():
        return
    names = {"aurora": "Aurora", "bytekart": "ByteKart", "greenleaf": "GreenLeaf"}
    orders, issues = clean(CSV.read_text())
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO tenants (id, name) VALUES (%s, %s)", names.items())
        cur.executemany(
            "INSERT INTO orders (tenant,order_id,phone,item,qty,total_bdt,order_date,status,payment,flags) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            [(o.tenant, o.order_id, o.phone, o.item, o.qty, o.total_bdt, o.order_date, o.status, o.payment, o.flags) for o in orders])
        cur.executemany(
            "INSERT INTO ingest_issues (line,tenant,order_id,kind,field,before,after,reason) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            [(i.line, i.tenant, i.order_id, i.kind, i.field, i.before, i.after, i.reason) for i in issues])
        cur.executemany(
            "INSERT INTO policies (tenant,version,effective_from,body,rules,created_by) VALUES (%s,%s,%s,%s,%s,'data pack')",
            [(p["tenant"], p["version"], p["effective_from"], p["body"], json.dumps(p["rules"])) for p in seed()])


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--report", action="store_true", help="only write reports/data-quality.md")
    if a.parse_args().report:
        (ROOT / "reports" / "data-quality.md").write_text(report(*clean(CSV.read_text())))
    else:
        with psycopg.connect(os.environ["DATABASE_URL"]) as c:
            migrate(c)
            load(c)
        print("database ready")
