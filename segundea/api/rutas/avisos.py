"""Avisos (bandeja de la app) y registro de tokens push."""
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ...db import conn
from ..comun import ok, no_encontrado

router = APIRouter()


@router.get("/api/avisos")
def lista(sin_leer: bool = False, tipo: str | None = None,
          limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    donde = []
    if sin_leer:
        donde.append("not leido")
    if tipo:
        donde.append("tipo = %(tipo)s")
    where = ("where " + " and ".join(donde)) if donde else ""
    p = {"tipo": tipo, "l": limit, "o": offset}
    with conn() as c:
        items = c.execute(f"select * from avisos {where} order by creado_en desc, id desc limit %(l)s offset %(o)s",
                          p).fetchall()
        n = c.execute(f"select count(*) as total, count(*) filter (where not leido) as sin_leer from avisos {where}",
                      p).fetchone()
    return ok({"total": n["total"], "sin_leer": n["sin_leer"], "items": items})


@router.post("/api/avisos/{aviso_id}/leido")
def leido(aviso_id: int):
    with conn() as c:
        r = c.execute("update avisos set leido = true where id = %s returning *", (aviso_id,)).fetchone()
    if not r:
        raise no_encontrado("El aviso")
    return ok(r)


@router.post("/api/avisos/leidos")
def todos_leidos():
    with conn() as c:
        n = c.execute("update avisos set leido = true where not leido").rowcount
    return ok({"ok": True, "marcados": n})


class Push(BaseModel):
    token: str = Field(..., min_length=10, max_length=500)
    plataforma: str | None = Field(None, max_length=30)


@router.post("/api/push/registrar")
def registrar(cuerpo: Push):
    with conn() as c:
        c.execute("""insert into push_tokens (token, plataforma) values (%s, %s)
                     on conflict (token) do update set plataforma = excluded.plataforma""",
                  (cuerpo.token.strip(), cuerpo.plataforma))
    return ok({"ok": True})
