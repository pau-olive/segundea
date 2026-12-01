"""Aplica db/schema.sql (idempotente) y luego db/migraciones/*.sql en orden, una sola vez cada una."""
from pathlib import Path
from .db import conn

RAIZ = Path(__file__).resolve().parent.parent / "db"


def main(_args=None) -> None:
    with conn() as c:
        c.execute(RAIZ.joinpath("schema.sql").read_text())
        c.execute("create table if not exists migraciones (nombre text primary key, en timestamptz default now())")
        hechas = {r["nombre"] for r in c.execute("select nombre from migraciones").fetchall()}
        for f in sorted(RAIZ.joinpath("migraciones").glob("*.sql")):
            if f.name not in hechas:
                c.execute(f.read_text())
                c.execute("insert into migraciones(nombre) values (%s)", (f.name,))
                print("migración aplicada:", f.name)
    print("esquema al día")
