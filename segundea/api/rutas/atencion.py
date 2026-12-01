"""Atención a compradores («Chats» → pestaña «Vendo»): lista, chat completo, mensajes y acciones.
Mismo estilo que negociaciones: en modo borrador NADA sale solo; el bot propone y Pau aprueba."""
import datetime as dt
import json
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ...db import conn
from ..comun import MADRID, ErrorApi, ok, modulo, lista_param, no_encontrado

router = APIRouter()

ESTADOS = {"abierta", "oferta", "acordada", "vendida", "humano", "cerrada"}
TERMINADAS = ("vendida", "cerrada")
SQL_FOTO_STOCK = "coalesce(a.imagenes->>0, s.fotos->>0)"


def _ahora() -> str:
    return dt.datetime.now(MADRID).isoformat(timespec="seconds")


@router.get("/api/atencion")
def lista(estado: str | None = Query(None, description="estados separados por coma, o «activas»"),
          stock_id: int | None = Query(None), limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    p = {"limit": limit, "offset": offset, "stock_id": stock_id}
    conds = []
    if estado == "activas":
        conds.append("cv.estado <> all(%(terminadas)s)")
        p["terminadas"] = list(TERMINADAS)
    else:
        estados = lista_param(estado, ESTADOS, "estado")
        if estados:
            conds.append("cv.estado = any(%(estados)s)")
            p["estados"] = estados
    if stock_id is not None:
        conds.append("cv.stock_id = %(stock_id)s")
    where = ("where " + " and ".join(conds)) if conds else ""
    with conn() as c:
        items = c.execute(f"""
            select cv.id, cv.stock_id, cv.plataforma, cv.conversacion_id, cv.comprador, cv.estado,
                   coalesce(f.nombre, s.titulo) as titulo, {SQL_FOTO_STOCK} as foto, s.precio_publicado,
                   cv.precio_ofrecido, cv.precio_actual, cv.precio_acordado, cv.mensajes -> -1 as ultimo_mensaje,
                   cv.motivo_humano, cv.programado_para, cv.creada_en, cv.actualizada_en,
                   exists (select 1 from jsonb_array_elements(cv.mensajes) m
                            where m->>'de' = 'bot' and not coalesce((m->>'enviado')::boolean, false)
                              and not coalesce((m->>'aprobado')::boolean, false)
                              and not coalesce((m->>'obsoleto')::boolean, false)) as pendiente_aprobar
              from conversaciones_venta cv
              join stock s on s.id = cv.stock_id
              left join fichas f on f.id = s.ficha_id
              left join anuncios a on a.id = s.anuncio_id
            {where} order by cv.actualizada_en desc, cv.id desc limit %(limit)s offset %(offset)s""", p).fetchall()
    return ok({"items": items})


def _completa(c, conv_id: int) -> dict:
    cv = c.execute("select * from conversaciones_venta where id = %s", (conv_id,)).fetchone()
    if not cv:
        raise no_encontrado("La conversación")
    s = c.execute(f"""select s.id, s.titulo, s.grado, s.estado, s.precio_publicado, s.plataformas, s.ficha_id,
                             f.nombre as ficha_nombre, {SQL_FOTO_STOCK} as foto
                        from stock s left join fichas f on f.id = s.ficha_id left join anuncios a on a.id = s.anuncio_id
                       where s.id = %s""", (cv["stock_id"],)).fetchone()
    datos = dict(cv.get("datos") or {})
    datos.pop("usadas", None)       # interno del redactor
    return {**cv, "datos": datos, "stock": s}


@router.get("/api/atencion/{conv_id}")
def detalle(conv_id: int):
    with conn() as c:
        return ok(_completa(c, conv_id))


def _anadir(c, conv_id: int, msg: dict, **campos) -> None:
    sets = ", ".join(f"{k} = %({k})s" for k in campos)
    c.execute(f"""update conversaciones_venta set mensajes = mensajes || jsonb_build_array(%(msg)s::jsonb),
                  actualizada_en = now() {', ' + sets if sets else ''} where id = %(id)s""",
              {"msg": json.dumps(msg, ensure_ascii=False), "id": conv_id, **campos})


class Mensaje(BaseModel):
    texto: str = Field(..., min_length=1, max_length=4000)
    de: Literal["pau", "comprador"]


@router.post("/api/atencion/{conv_id}/mensaje")
def mensaje(conv_id: int, cuerpo: Mensaje):
    texto = cuerpo.texto.strip()
    if not texto:
        raise ErrorApi(422, "El mensaje está vacío")
    with conn() as c:
        cv = _completa(c, conv_id)
        if cuerpo.de == "pau":
            if cv["estado"] in TERMINADAS:
                raise ErrorApi(409, f"La conversación está {cv['estado']}: ya no admite mensajes")
            # lo escribe Pau: es suyo, va aprobado (sale cuando el canal lo envíe)
            _anadir(c, conv_id, {"de": "pau", "texto": texto, "en": _ahora(), "enviado": False, "aprobado": True})
            return ok(_completa(c, conv_id))
    # del comprador: el bot lo registra y propone respuesta según el modo
    responder = modulo("atencion", "responder")
    try:
        prop = dict(responder(cv["stock_id"], cv["conversacion_id"], texto, plataforma=cv["plataforma"]) or {})
    except (ValueError, LookupError) as e:
        raise ErrorApi(409, f"El bot no ha podido responder: {e}")
    with conn() as c:
        return ok({**_completa(c, conv_id), "propuesta": prop})


class Nueva(BaseModel):
    stock_id: int
    texto: str = Field(..., min_length=1, max_length=4000)
    conversacion_id: str | None = Field(None, max_length=200)
    comprador: str | None = Field(None, max_length=200)
    plataforma: str = Field("wallapop", min_length=2, max_length=40, pattern="^[a-z0-9_]+$")


@router.post("/api/atencion")
def nueva(cuerpo: Nueva):
    """Mensaje de un comprador pegado a mano (mientras no haya canal con Wallapop): crea el chat si no existe."""
    with conn() as c:
        if not c.execute("select 1 from stock where id = %s", (cuerpo.stock_id,)).fetchone():
            raise no_encontrado("Esa pieza de stock")
    conv_id = cuerpo.conversacion_id or f"manual:{cuerpo.stock_id}:{(cuerpo.comprador or 'comprador').strip().lower()}"
    responder = modulo("atencion", "responder")
    try:
        prop = dict(responder(cuerpo.stock_id, conv_id, cuerpo.texto.strip(), plataforma=cuerpo.plataforma,
                              comprador=cuerpo.comprador) or {})
    except (ValueError, LookupError) as e:
        raise ErrorApi(409, f"El bot no ha podido responder: {e}")
    with conn() as c:
        return ok({**_completa(c, prop["conversacion"]), "propuesta": prop}, status=201)


@router.post("/api/atencion/{conv_id}/aprobar_mensaje")
def aprobar_mensaje(conv_id: int):
    """El visto bueno de Pau al último borrador del bot. Lo envía el proceso de atención a su hora."""
    with conn() as c:
        cv = _completa(c, conv_id)
        msgs = cv["mensajes"] or []
        idx = next((i for i in range(len(msgs) - 1, -1, -1)
                    if msgs[i].get("de") == "bot" and not msgs[i].get("enviado") and not msgs[i].get("aprobado")
                    and not msgs[i].get("obsoleto")), None)
        if idx is None:
            raise ErrorApi(409, "No hay ningún borrador del bot pendiente de aprobar")
        c.execute("""update conversaciones_venta set mensajes = jsonb_set(mensajes, %s::text[],
                       (mensajes -> %s::int) || jsonb_build_object('aprobado', true, 'aprobado_en', %s::text)),
                     actualizada_en = now() where id = %s""", ([str(idx)], idx, _ahora(), conv_id))
        return ok(_completa(c, conv_id))


@router.post("/api/atencion/{conv_id}/tomar")
def tomar(conv_id: int):
    """Pau la lleva a mano: el bot deja de contestar en este chat."""
    with conn() as c:
        cv = _completa(c, conv_id)
        if cv["estado"] in TERMINADAS:
            raise ErrorApi(409, f"La conversación ya está {cv['estado']}")
        c.execute("""update conversaciones_venta set estado = 'humano', motivo_humano = coalesce(motivo_humano,
                     'La ha tomado Pau'), actualizada_en = now() where id = %s""", (conv_id,))
        return ok(_completa(c, conv_id))


@router.post("/api/atencion/{conv_id}/cerrar")
def cerrar(conv_id: int):
    with conn() as c:
        cv = _completa(c, conv_id)
        if cv["estado"] == "cerrada":
            raise ErrorApi(409, "La conversación ya está cerrada")
        # los borradores sin enviar ya no salen
        msgs = [{**m, "obsoleto": True} if m.get("de") == "bot" and not m.get("enviado") else m
                for m in cv["mensajes"] or []]
        c.execute("""update conversaciones_venta set estado = 'cerrada', mensajes = %s::jsonb, programado_para = null,
                     actualizada_en = now() where id = %s""", (json.dumps(msgs, ensure_ascii=False), conv_id))
        return ok(_completa(c, conv_id))
