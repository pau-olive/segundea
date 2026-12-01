"""Traducción de lo que devuelve Wallapop a columnas de `anuncios`, y escrituras comunes."""
import json
from datetime import datetime, timezone

from .reglas import intervalo

WEB = "https://es.wallapop.com/item/"


def ts_ms(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc) if ms else None


def ts_s(s):
    return datetime.fromtimestamp(s, timezone.utc) if s else None


def _flag(d, clave) -> bool:
    return bool((d.get(clave) or {}).get("flag"))


def _url_imagen(img: dict) -> str | None:
    urls = img.get("urls") or img.get("urls_by_size") or {}
    return urls.get("medium") or urls.get("big") or urls.get("original") or urls.get("small")


def de_busqueda(it: dict) -> dict:
    """Item de /search → columnas."""
    loc = it.get("location") or {}
    return {
        "item_id": it["id"],
        "titulo": it.get("title") or "",
        "descripcion": it.get("description"),
        "precio": float((it.get("price") or {}).get("amount") or 0),
        "moneda": (it.get("price") or {}).get("currency") or "EUR",
        "categoria_id": it.get("category_id"),
        "vendedor_id": it.get("user_id"),
        "ciudad": loc.get("city"), "cp": loc.get("postal_code"), "region": loc.get("region"),
        "lat": loc.get("latitude"), "lon": loc.get("longitude"),
        "pais": loc.get("country_code"),               # ES, PT, IT, AD... (no es columna: va en raw)
        "envio": (it.get("shipping") or {}).get("user_allows_shipping"),
        "imagenes": [u for u in (_url_imagen(i) for i in it.get("images") or []) if u],
        "url": WEB + (it.get("web_slug") or it["id"]),
        "publicado_en": ts_ms(it.get("created_at")),
        "modificado_en": ts_ms(it.get("modified_at")),
        "reservado": _flag(it, "reserved"),
        "bump": ((it.get("bump") or {}).get("type") or "none") != "none",   # anuncio destacado (sale fuera de orden)
    }


def de_detalle(d: dict) -> dict:
    """Respuesta de /items/<id> → columnas (precio, reservado, vendido, condición, contadores, atributos)."""
    ta = d.get("type_attributes") or {}
    atributos = {k: (v or {}).get("value") for k, v in ta.items() if k != "condition" and isinstance(v, dict)}
    for c in d.get("characteristics_details") or []:
        if c.get("attribute") and c.get("value"):
            atributos.setdefault("detalles", {})[c["attribute"]] = c["value"]
    if (d.get("characteristics") or {}).get("text"):
        atributos["caracteristicas"] = d["characteristics"]["text"]
    cont = d.get("counters") or {}
    precio = ((d.get("price") or {}).get("cash") or {}).get("amount")
    titulo = d.get("title")
    titulo = titulo.get("original") if isinstance(titulo, dict) else titulo
    desc = d.get("description")
    desc = desc.get("original") if isinstance(desc, dict) else desc
    loc = d.get("location") or {}
    return {
        "item_id": d.get("id"),
        "titulo": titulo, "descripcion": desc,
        "precio": float(precio) if precio is not None else None,
        "reservado": _flag(d, "reserved"),
        "vendido": _flag(d, "sold"),
        "condicion": (ta.get("condition") or {}).get("value"),
        "vistas": cont.get("views"), "favoritos": cont.get("favorites"), "conversaciones": cont.get("conversations"),
        "atributos": atributos,
        "envio": (d.get("shipping") or {}).get("user_allows_shipping"),
        "vendedor_id": (d.get("user") or {}).get("id"),
        "imagenes": [u for u in (_url_imagen(i) for i in d.get("images") or []) if u],
        "modificado_en": ts_s(d.get("modified_date")),
        "url": WEB + (d.get("slug") or d.get("id") or ""),
        "ciudad": loc.get("city"), "cp": loc.get("postal_code"),
        "lat": loc.get("latitude"), "lon": loc.get("longitude"), "pais": loc.get("country_code"),
        "categoria_id": int(d["taxonomy"][0]["id"]) if d.get("taxonomy") else None,
    }


def historial(c, anuncio_id: str, tipo: str, antes=None, despues=None) -> None:
    c.execute("insert into historial (anuncio_id, tipo, antes, despues) values (%s,%s,%s::jsonb,%s::jsonb)",
              (anuncio_id, tipo, json.dumps(antes, default=str) if antes is not None else None,
               json.dumps(despues, default=str) if despues is not None else None))


def con_oportunidad(c, ids: list[str]) -> set[str]:
    """De esos anuncios, los que tienen oportunidad viva o negociación abierta (se siguen cada hora)."""
    if not ids:
        return set()
    filas = c.execute("""
        select anuncio_id from oportunidades where anuncio_id = any(%s)
               and estado in ('nueva','vista','negociando','aprobada')
        union
        select anuncio_id from negociaciones where anuncio_id = any(%s)
               and estado not in ('cerrada','perdida','cancelada')""", (ids, ids)).fetchall()
    return {f["anuncio_id"] for f in filas}


def proxima(fila: dict, ahora: datetime, oportunidad: bool, estado: str | None = None):
    irrelevante = fila.get("normalizado_en") is not None and fila.get("ficha_id") is None
    return ahora + intervalo(estado or fila["estado"], fila.get("publicado_en"), ahora, oportunidad, irrelevante,
                             sin_ficha=fila.get("ficha_id") is None)
