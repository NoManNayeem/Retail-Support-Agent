"""Each pytest process gets its own throwaway database, so suites can run side by side."""
import os

import psycopg
import pytest

OWNER = os.environ.get("TEST_OWNER_URL", "postgresql://owner:owner@localhost:5433")
NAME = f"test_{os.getpid()}"
os.environ.update(DATABASE_URL=f"{OWNER}/{NAME}", APP_DB_PASSWORD="local-app-password", SESSION_SECRET="test", COOKIE_SECURE="0",
                  STAFF_USERS="ops:p:admin:aurora|bytekart|greenleaf;rina:p:approver:aurora|bytekart;karim:p:approver:aurora",
                  ORDER_WAIT_S="0.6", REFUND_BACKOFF_S="0.05", PAYMENT_TIMEOUT_S="1", REFUND_LEASE_S="4", PER_CUSTOMER_PER_MINUTE="500")

from ingest.load import load, migrate  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    with psycopg.connect(f"{OWNER}/postgres", autocommit=True) as admin:
        admin.execute("SELECT pg_advisory_lock(77)")  # roles belong to the whole server
        admin.execute(f"CREATE DATABASE {NAME}")
        with psycopg.connect(os.environ["DATABASE_URL"]) as c:
            migrate(c)
            load(c)
        admin.execute("SELECT pg_advisory_unlock(77)")
        yield
        admin.execute(f"DROP DATABASE {NAME} WITH (FORCE)")


@pytest.fixture
def sql():
    """Owner access for arranging and checking; the code under test never has it."""
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=psycopg.rows.dict_row) as c:
        yield lambda q, *a: (lambda cur: cur.fetchall() if cur.description else None)(c.execute(q, a))


@pytest.fixture
def clean(sql):
    from ingest.clean import clean as parse
    from ingest.load import CSV
    sql("TRUNCATE events, conversations, refund_cases, refund_attempts, handovers, notifications, audit_log, llm_calls CASCADE")
    for o in parse(CSV.read_text())[0]:
        sql("UPDATE orders SET status=%s, address=NULL, total_bdt=%s WHERE tenant=%s AND order_id=%s AND (status IS DISTINCT FROM %s OR address IS NOT NULL)", o.status, o.total_bdt, o.tenant, o.order_id, o.status)
    sql("UPDATE tenants SET switches='{\"replies\":true,\"cancel\":true,\"address_change\":true,\"auto_refund\":true,\"payouts\":true}'")


@pytest.fixture(scope="session")
async def pool():
    from app import db
    await db.pool.open(wait=True)
    yield
    await db.pool.close()
