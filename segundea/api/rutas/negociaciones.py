"""Negociaciones: lista, ficha completa, mensajes (de Pau o del vendedor) y acciones.
En modo borrador NADA se envía solo: el bot propone y Pau aprueba (`aprobar_mensaje`)."""
import datetime as dt
import json
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ...db import conn
from ..comun import MADRID, ErrorApi, ok, modulo, lista_param, anuncio, no_encontrado, SQL_FOTO

router = APIRouter()

ESTADOS = {"preparada", "preguntando", "ofertado", "contraoferta", "cerrada", "perdida", "humano", "cancelada"}
TERMINADAS = ("cerrada", "perdida", "cancelada")


@router.get("/api/negociaciones")
def lista(estado: str | None = Query(None, description="estados separados por coma, o «activas»"),
          limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    p = {"limit": limit, "offset": offset}
    if estado == "activas":
        where = "where n.estado <> all(%(terminadas)s)"
        p["terminadas"] = list(TERMINADAS)
    else:
        estados = lista_param(estado, ESTADOS, "estado")
        where = "where n.estado = any(%(estados)s)" if estados else ""
        p["estados"] = estados
    with conn() as c:
        items = c.execute(f"""
            select n.id, n.anuncio_id, a.titulo, {SQL_FOTO} as foto, n.estado, n.modo, n.apertura, n.maximo,
                   n.precio_actual, n.precio_acordado, n.mensajes -> -1 as ultimo_mensaje, n.motivo_humano,
                   n.creada_en, n.actualizada_en
            from negociaciones n join anuncios a on a.id = n.anuncio_id
            {where} order by n.actualizada_en desc, n.id desc limit %(limit)s offset %(offset)s""", p).fetchall()
    return ok({"items": items})


def _completa(c, neg_id: int) -> dict:
    n = c.execute("select * from negociaciones where id = %s", (neg_id,)).fetchone()
    if not n:
        raise no_encontrado("La negociación")
    return {**n, "anuncio": anuncio(c, n["anuncio_id"])}


@router.get("/api/negociaciones/{neg_id}")
def detalle(neg_id: int):
    with conn() as c:
        return ok(_completa(c, neg_id))


def _anadir(c, neg_id: int, msg: dict, **campos) -> None:
    sets = ", ".join(f"{k} = %({k})s" for k in campos)
    c.execute(f"""update negociaciones set mensajes = mensajes || jsonb_build_array(%(msg)s::jsonb),
                  actualizada_en = now() {', ' + sets if sets else ''} where id = %(id)s""",
              {"msg": json.dumps(msg, ensure_ascii=False), "id": neg_id, **campos})


class Mensaje(BaseModel):
    texto: str = Field(..., min_length=1, max_length=4000)
    de: Literal["pau", "vendedor"]


@router.post("/api/negociaciones/{neg_id}/mensaje")
def mensaje(neg_id: int, cuerpo: Mensaje):
    texto = cuerpo.texto.strip()
    if not texto:
        raise ErrorApi(422, "El mensaje está vacío")
    with conn() as c:
        n = _completa(c, neg_id)
        if n["estado"] in TERMINADAS:
            raise ErrorApi(409, f"La negociación está {n['estado']}: ya no admite mensajes")
        if cuerpo.de == "pau":
            # lo escribe Pau: queda guardado; no se envía nada desde aquí
            _anadir(c, neg_id, {"de": "pau", "texto": texto, "en": _ahora(c), "enviado": False})
            return ok(_completa(c, neg_id))
    # del vendedor: el negociador lo registra y propone respuesta (siempre en borrador)
    siguiente = modulo("negociador", "siguiente_mensaje")
    try:
        prop = dict(siguiente(neg_id, texto) or {})
    except (ValueError, LookupError) as e:
        raise ErrorApi(409, f"El negociador no ha podido responder: {e}")
    with conn() as c:
        n = _completa(c, neg_id)
        msgs = n["mensajes"] or []
        # Por si el negociador no guarda él mismo el mensaje del vendedor o su propuesta: sin duplicar.
        if not any(m.get("de") == "vendedor" and m.get("texto") == texto for m in msgs[-5:]):
            _anadir(c, neg_id, {"de": "vendedor", "texto": texto, "en": _ahora(c)})
        pt = (prop.get("texto") or "").strip()
        if pt and not any(m.get("de") == "bot" and m.get("texto") == pt for m in msgs[-5:]):
            campos = {}
            if prop.get("estado") in ESTADOS:
                campos["estado"] = "humano" if prop.get("pasar_a_humano") else prop["estado"]
            if isinstance(prop.get("precio"), (int, float)):
                campos["precio_actual"] = prop["precio"]
            _anadir(c, neg_id, {"de": "bot", "texto": pt, "en": _ahora(c), "enviado": False}, **campos)
        return ok({**_completa(c, neg_id), "propuesta": prop})


def _ahora(_c=None) -> str:
    return dt.datetime.now(MADRID).isoformat(timespec="seconds")


@router.post("/api/negociaciones/{neg_id}/tomar")
def tomar(neg_id: int):
    """Pau se encarga a mano: el bot deja de proponer."""
    with conn() as c:
        n = _completa(c, neg_id)
        if n["estado"] in TERMINADAS:
            raise ErrorApi(409, f"La negociación ya está {n['estado']}")
        c.execute("""update negociaciones set estado = 'humano', motivo_humano = coalesce(motivo_humano,
                     'La ha tomado Pau'), actualizada_en = now() where id = %s""", (neg_id,))
        return ok(_completa(c, neg_id))


@router.post("/api/negociaciones/{neg_id}/aprobar_mensaje")
def aprobar_mensaje(neg_id: int):
    """Marca como aprobado el último borrador del bot (el de Pau). Lo envía el proceso negociador."""
    with conn() as c:
        n = _completa(c, neg_id)
        msgs = n["mensajes"] or []
        idx = next((i for i in range(len(msgs) - 1, -1, -1)
                    if msgs[i].get("de") == "bot" and not msgs[i].get("enviado") and not msgs[i].get("aprobado")),
                   None)
        if idx is None:
            raise ErrorApi(409, "No hay ningún borrador del bot pendiente de aprobar")
        c.execute("""update negociaciones set mensajes = jsonb_set(mensajes, %s::text[],
                       (mensajes -> %s::int) || jsonb_build_object('aprobado', true, 'aprobado_en', %s::text)),
                     actualizada_en = now() where id = %s""", ([str(idx)], idx, _ahora(c), neg_id))
        return ok(_completa(c, neg_id))


@router.post("/api/negociaciones/{neg_id}/cancelar")
def cancelar(neg_id: int):
    with conn() as c:
        n = _completa(c, neg_id)
        if n["estado"] in TERMINADAS:
            raise ErrorApi(409, f"La negociación ya está {n['estado']}")
        c.execute("update negociaciones set estado = 'cancelada', actualizada_en = now() where id = %s", (neg_id,))
        # la oportunidad vuelve a la lista si estaba «negociando»
        c.execute("update oportunidades set estado = 'vista' where anuncio_id = %s and estado = 'negociando'",
                  (n["anuncio_id"],))
        return ok(_completa(c, neg_id))
