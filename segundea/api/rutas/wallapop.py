"""Canal de chat de Wallapop: estado, código de verificación y reanudar tras un freno.
No abre el navegador desde la API: eso lo hace el proceso negociador."""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from ...db import conn
from ..comun import ok

router = APIRouter()


class Codigo(BaseModel):
    codigo: str = Field(..., min_length=3, max_length=12, pattern=r"^[0-9A-Za-z-]+$")


@router.get("/api/wallapop/estado")
def estado():
    with conn() as c:
        aj = {r["clave"]: r["valor"] for r in c.execute(
            "select clave, valor from ajustes where clave in ('negociador_modo','mensajes_hora','chats_nuevos_dia')")}
        f = c.execute("select pausado_hasta from limitador where clave='wallapop_chat' and pausado_hasta > now()").fetchone()
        motivo = c.execute("""select cuerpo, creado_en from avisos where titulo = 'Freno en wallapop_chat'
                              order by id desc limit 1""").fetchone() if f else None
    return ok({"modo": aj.get("negociador_modo", "borrador"), "mensajes_hora": aj.get("mensajes_hora"),
               "chats_nuevos_dia": aj.get("chats_nuevos_dia"),
               "frenado_hasta": f["pausado_hasta"] if f else None, "motivo_freno": motivo})


@router.post("/api/wallapop/codigo")
def codigo(cuerpo: Codigo):
    """El código que Wallapop manda al iniciar sesión; el negociador lo recoge y lo vacía."""
    with conn() as c:
        c.execute("""insert into ajustes (clave, valor) values ('wallapop_codigo', to_jsonb(%s::text))
                     on conflict (clave) do update set valor = excluded.valor, actualizado = now()""",
                  (cuerpo.codigo.strip(),))
    return ok({"ok": True})


@router.post("/api/wallapop/reanudar")
def reanudar():
    """Quita el freno del chat (después de revisar la captura y el motivo del aviso)."""
    with conn() as c:
        c.execute("update limitador set pausado_hasta = null where clave = 'wallapop_chat'")
    return ok({"ok": True})
