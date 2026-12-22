"""Database access. Every transaction names whose data it may touch; there is no unscoped query path."""
from contextlib import asynccontextmanager

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.config import settings

pool = AsyncConnectionPool(settings.database_url, min_size=1, max_size=15, open=False, timeout=15,
                           kwargs={"row_factory": dict_row}, check=AsyncConnectionPool.check_connection)


@asynccontextmanager
async def _tx(role: str, **ctx: str):
    async with pool.connection() as conn, conn.transaction():
        await conn.execute(f"SET LOCAL ROLE {role}")  # role is a literal from the three functions below
        for k, v in ctx.items():
            await conn.execute("SELECT set_config(%s, %s, true)", (f"app.{k}", v))
        yield conn


def customer(tenant: str, phone: str):
    return _tx("app_customer", tenant=tenant, phone=phone)


def staff(tenants: list[str]):
    return _tx("app_staff", tenants=",".join(tenants))


def worker():
    return _tx("app_worker")


async def one(conn, q, *a):
    return await (await conn.execute(q, a)).fetchone()


async def rows(conn, q, *a):
    return await (await conn.execute(q, a)).fetchall()
