"""Seguimiento de NUESTROS anuncios de venta (stock.plataformas, ampliación 9/11).

Cada hora se pide el detalle de cada item_id de Wallapop que Pau tiene publicado y se guarda en su
entrada de `stock.plataformas`: vistas, favoritos, conversaciones, reservado, vendido, desaparecido,
revisado_en. No se crean filas en `anuncios` ni cuentan como ventas de mercado (las ventas propias las
apunta la API al marcar vendido)."""
import json
import time

import psycopg

from ..db import conn
from . import wallapop
from .datos import de_detalle

CADA = "1 hour"
_cache = {"en": 0.0, "ids": frozenset()}


def _sin_columna(e: Exception) -> bool:
    return isinstance(e, psycopg.errors.UndefinedColumn)


def item_ids_propios(max_edad: float = 300) -> frozenset:
    """item_id de Wallapop de todo nuestro stock (para no meterlos como anuncios de mercado)."""
    if time.monotonic() - _cache["en"] < max_edad:
        return _cache["ids"]
    try:
        with conn() as c:
            filas = c.execute("""select distinct p->>'item_id' as item_id
                                 from stock, jsonb_array_elements(coalesce(plataformas,'[]'::jsonb)) p
                                 where p->>'plataforma'='wallapop' and p->>'item_id' is not null""").fetchall()
        ids = frozenset(f["item_id"] for f in filas)
    except psycopg.Error as e:
        if not _sin_columna(e):
            raise
        ids = frozenset()           # aún sin la migración 110
    _cache.update(en=time.monotonic(), ids=ids)
    return ids


def olvidar_cache() -> None:
    _cache["en"] = 0.0


def vencidos(limite: int = 50) -> list[tuple[int, str]]:
    """(stock_id, item_id) publicados en Wallapop sin revisar en la última hora."""
    try:
        with conn() as c:
            filas = c.execute(f"""
                select s.id as stock_id, p->>'item_id' as item_id
                from stock s, jsonb_array_elements(coalesce(s.plataformas,'[]'::jsonb)) p
                where s.estado = 'publicado' and p->>'plataforma'='wallapop' and p->>'item_id' is not null
                  and coalesce((p->>'vendido')::boolean, false) = false
                  and coalesce((p->>'desaparecido')::boolean, false) = false
                  and (p->>'revisado_en' is null or (p->>'revisado_en')::timestamptz < now() - interval '{CADA}')
                order by p->>'revisado_en' nulls first limit %s""", (limite,)).fetchall()
    except psycopg.Error as e:
        if _sin_columna(e):
            return []
        raise
    return [(f["stock_id"], f["item_id"]) for f in filas]


def _guardar(stock_id: int, item_id: str, datos: dict) -> None:
    """Mezcla `datos` en la entrada de plataformas con ese item_id (resto del array intacto)."""
    with conn() as c:
        c.execute("""update stock set plataformas = (
                         select coalesce(jsonb_agg(case when p->>'plataforma'='wallapop' and p->>'item_id'=%s
                                                        then p || %s::jsonb else p end order by o), '[]'::jsonb)
                         from jsonb_array_elements(plataformas) with ordinality as t(p, o))
                     where id=%s""", (item_id, json.dumps(datos, default=str), stock_id))


def revisar_propio(stock_id: int, item_id: str) -> dict:
    with conn() as c:
        ahora = c.execute("select now() as t").fetchone()["t"].isoformat()
    try:
        d = wallapop.pedir(f"/items/{item_id}")
    except wallapop.NoExiste:
        datos = {"desaparecido": True, "revisado_en": ahora}
    else:
        det = de_detalle(d)
        datos = {"vistas": det["vistas"], "favoritos": det["favoritos"], "conversaciones": det["conversaciones"],
                 "reservado": det["reservado"], "vendido": det["vendido"], "revisado_en": ahora}
        if det["precio"] is not None:
            datos["precio_visto"] = det["precio"]
    _guardar(stock_id, item_id, datos)
    return datos


def revisar_vencidos(limite: int = 50) -> int:
    n = 0
    for stock_id, item_id in vencidos(limite):
        revisar_propio(stock_id, item_id)
        n += 1
    return n
