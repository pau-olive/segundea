"""Acceso a Postgres. Uso:
    from segundea.db import conn, ajuste
    with conn() as c:
        c.execute("select 1")
Las filas salen como dict.
"""
import json
from contextlib import contextmanager
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from .config import DATABASE_URL

_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=10,
                               kwargs={"row_factory": dict_row, "autocommit": False}, open=True)
    return _pool


@contextmanager
def conn():
    """Conexión con transacción: commit al salir bien, rollback si hay excepción."""
    with pool().connection() as c:
        yield c


def ajuste(clave: str, defecto=None):
    with conn() as c:
        r = c.execute("select valor from ajustes where clave=%s", (clave,)).fetchone()
    return r["valor"] if r else defecto


def poner_ajuste(clave: str, valor) -> None:
    with conn() as c:
        c.execute("""insert into ajustes(clave, valor) values (%s, %s::jsonb)
                     on conflict (clave) do update set valor=excluded.valor, actualizado=now()""",
                  (clave, json.dumps(valor)))
