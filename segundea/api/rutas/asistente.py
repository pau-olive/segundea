"""Asistente: se monta el router de segundea.asistente si existe. Si no, POST /api/asistente → 503
y GET /api/asistente/{conversacion} se sirve leyendo la base (la conversación ya guardada)."""
import importlib
import uuid

from fastapi import APIRouter, Body

from ...db import conn
from ..comun import ErrorApi, ok


def router_del_asistente():
    """(router, motivo): el APIRouter de segundea.asistente (atributo `router`, o submódulo router.py
    con su `router`), o None y por qué no está."""
    try:
        m = importlib.import_module("segundea.asistente")
    except ImportError as e:
        return None, f"El módulo «asistente» aún no está disponible ({e})"
    r = getattr(m, "router", None)
    if r is None:
        try:
            r = importlib.import_module("segundea.asistente.router")
        except ImportError as e:
            return None, f"El módulo «asistente» no tiene router ({e})"
    if not isinstance(r, APIRouter):
        r = getattr(r, "router", None)
    if not isinstance(r, APIRouter):
        return None, "segundea.asistente.router no es un APIRouter de FastAPI"
    return r, None


def prefijo_para(r: APIRouter) -> str:
    """Si las rutas del asistente ya empiezan por /api, se montan tal cual; si no, bajo /api."""
    rutas = [getattr(x, "path", "") for x in r.routes]
    return "" if rutas and all(p.startswith("/api/") or p == "/api" for p in rutas) else "/api"


def rutas_reserva(motivo: str) -> APIRouter:
    reserva = APIRouter()

    @reserva.post("/api/asistente")
    def asistente_no_disponible(_cuerpo: dict = Body(None)):
        raise ErrorApi(503, motivo)

    @reserva.get("/api/asistente/{conversacion}")
    def conversacion(conversacion: uuid.UUID):
        with conn() as c:
            filas = c.execute("""select rol, contenido, creado_en from asistente_mensajes
                                 where conversacion = %s order by id""", (conversacion,)).fetchall()
        return ok({"mensajes": [{"rol": f["rol"], "texto": _texto(f["contenido"]), "creado_en": f["creado_en"]}
                                for f in filas]})
    return reserva


def _texto(contenido) -> str:
    """Saca el texto de los content blocks de la API de Anthropic (o de un texto suelto)."""
    if isinstance(contenido, str):
        return contenido
    if isinstance(contenido, dict):
        contenido = [contenido]
    if isinstance(contenido, list):
        return "".join(b.get("text", "") for b in contenido if isinstance(b, dict) and b.get("type") == "text")
    return ""
