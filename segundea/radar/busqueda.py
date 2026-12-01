"""Búsquedas en Wallapop: alta de anuncios nuevos y actualización de los ya conocidos."""
import json
from datetime import datetime, timezone

from ..db import ajuste, conn
from ..normalizar.nucleo import fuera_de_espana
from . import wallapop
from .datos import con_oportunidad, de_busqueda, historial, proxima
from .reglas import transiciones

ZONA_DEFECTO = {"lat": 41.3874, "lon": 2.1686}


def _params(keywords: str | None, fila_busqueda: dict | None = None) -> dict:
    zona = ajuste("zona", ZONA_DEFECTO) or ZONA_DEFECTO
    p = {"latitude": zona.get("lat", ZONA_DEFECTO["lat"]), "longitude": zona.get("lon", ZONA_DEFECTO["lon"]),
         "order_by": "newest", "source": "search_box"}
    if keywords:
        p["keywords"] = keywords
    b = fila_busqueda or {}
    if b.get("categoria_id"):
        p["category_ids"] = b["categoria_id"]
    if b.get("precio_min") is not None:
        p["min_sale_price"] = float(b["precio_min"])
    if b.get("precio_max") is not None:
        p["max_sale_price"] = float(b["precio_max"])
    return p


def _insertar(c, a: dict, nicho, busqueda_id, raw) -> None:
    """Alta de un anuncio. Los de fuera de España (Wallapop mezcla Portugal, Italia, Andorra...) se guardan ya
    descartados y sin revisión: cuentan como vistos (para cortar la paginación) pero no gastan peticiones,
    no son comparables ni oportunidades. La API de búsqueda no tiene filtro de país fiable."""
    aid = "wallapop:" + a["item_id"]
    if fuera_de_espana(a.get("pais"), a.get("cp")):
        estado, revisar = "descartado", None
    else:
        estado, revisar = ("reservado" if a["reservado"] else "activo"), datetime.now(timezone.utc)
    c.execute("""insert into anuncios (id, plataforma, item_id, nicho, busqueda_id, titulo, descripcion, precio, moneda,
                   precio_inicial, categoria_id, vendedor_id, ciudad, cp, region, lat, lon, envio, imagenes, url,
                   publicado_en, modificado_en, estado, proxima_revision, raw)
                 values (%s,'wallapop',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s::jsonb)""",
              (aid, a["item_id"], nicho, busqueda_id, a["titulo"], a["descripcion"], a["precio"], a["moneda"],
               a["precio"], a["categoria_id"], a["vendedor_id"], a["ciudad"], a["cp"], a["region"], a["lat"], a["lon"],
               a["envio"], json.dumps(a["imagenes"]), a["url"], a["publicado_en"], a["modificado_en"],
               estado, revisar, json.dumps(raw)))
    historial(c, aid, "alta", None, {"precio": a["precio"], "titulo": a["titulo"], "reservado": a["reservado"]})


def _actualizar(c, f: dict, a: dict, ahora, oportunidad: bool, raw) -> int:
    """Anuncio ya conocido visto vivo en una búsqueda. Devuelve nº de eventos de historial."""
    estado, eventos = transiciones(f["estado"], f["precio"], a["precio"], a["reservado"])
    for tipo, antes, despues in eventos:
        historial(c, f["id"], tipo, antes, despues)
    texto_cambia = (f["titulo"] or "") != (a["titulo"] or "") or (f["descripcion"] or "") != (a["descripcion"] or "")
    foto_cambia = (f["imagenes"] or [None])[0] != (a["imagenes"] or [None])[0]
    prox = f["proxima_revision"]
    if estado == "descartado":                     # lo descartó el motor: no se vuelve a revisar
        prox = None
    elif f["ultima_revision"] is not None:          # con detalle pendiente no se toca: sigue «ya»
        nueva = proxima(f, ahora, oportunidad, estado)
        prox = nueva if (prox is None or prox < nueva or f["estado"] != estado) else prox
    c.execute("""update anuncios set titulo=%s, descripcion=%s, precio=%s, envio=%s, imagenes=%s::jsonb, url=%s,
                   modificado_en=%s, estado=%s, ultima_vez=now(), proxima_revision=%s,
                   fin_en = case when %s in ('activo','reservado') then null else fin_en end,
                   normalizado_en = case when %s then null else normalizado_en end,
                   foto_hash = case when %s then null else foto_hash end,
                   raw = coalesce(raw,'{}'::jsonb) || %s::jsonb
                 where id=%s""",
              (a["titulo"], a["descripcion"], a["precio"], a["envio"], json.dumps(a["imagenes"]), a["url"],
               a["modificado_en"], estado, prox, estado, texto_cambia, foto_cambia, json.dumps(raw), f["id"]))
    if any(e[0] == "reaparecido" for e in eventos) and f["estado"] == "republicado":
        c.execute("update anuncios set republicado_de=null where republicado_de=%s", (f["id"],))
    return len(eventos)


def guardar_pagina(items: list[dict], nicho, busqueda_id) -> dict:
    """Guarda una página de resultados. Devuelve {"ids", "nuevos", "conocidos", "cambios"}."""
    ahora = datetime.now(timezone.utc)
    from .propios import item_ids_propios
    vistos = set(item_ids_propios())        # nuestros anuncios de venta no son mercado
    items = [it for it in items if it.get("id") and not (it["id"] in vistos or vistos.add(it["id"]))]
    ids, nuevos, conocidos, cambios = [], [], 0, 0
    with conn() as c:
        aids = ["wallapop:" + it["id"] for it in items]
        existentes = {f["id"]: f for f in c.execute(
            """select id, estado, precio, titulo, descripcion, imagenes, publicado_en, normalizado_en, ficha_id,
                      ultima_revision, proxima_revision from anuncios where id = any(%s) for update""",
            (aids,)).fetchall()}
        oport = con_oportunidad(c, list(existentes))
        for it in items:
            a = de_busqueda(it)
            aid = "wallapop:" + a["item_id"]
            f = existentes.get(aid)
            if f is None:
                _insertar(c, a, nicho, busqueda_id, it)
                nuevos.append(aid)
            else:
                if not a["bump"]:
                    conocidos += 1
                cambios += _actualizar(c, f, a, ahora, aid in oport, it)
            ids.append(aid)
    return {"ids": ids, "nuevos": nuevos, "conocidos": conocidos, "cambios": cambios}


def recorrer(keywords: str | None, nicho, busqueda_id, paginas: int, parar_en_vistos: bool = False,
             fila_busqueda: dict | None = None, siguiente: str | None = None) -> dict:
    """Pagina una búsqueda. Con `parar_en_vistos` corta cuando media página ya era conocida.
    Devuelve {"ids","nuevos","cambios","paginas","siguiente"} (siguiente = token para continuar)."""
    params = {"next_page": siguiente} if siguiente else _params(keywords, fila_busqueda)
    total = {"ids": [], "nuevos": [], "cambios": 0, "paginas": 0, "siguiente": None}
    for _ in range(max(1, paginas)):
        d = wallapop.pedir("/search", params)
        items = (((d.get("data") or {}).get("section") or {}).get("payload") or {}).get("items") or []
        total["paginas"] += 1
        if items:
            r = guardar_pagina(items, nicho, busqueda_id)
            total["ids"] += r["ids"]
            total["nuevos"] += r["nuevos"]
            total["cambios"] += r["cambios"]
        nxt = (d.get("meta") or {}).get("next_page")
        total["siguiente"] = nxt
        if not items or not nxt:
            total["siguiente"] = None
            break
        if parar_en_vistos and r["conocidos"] * 2 >= len(items):
            break
        params = {"next_page": nxt}
    return total


def buscar(keywords: str, nicho: str | None = None, paginas: int = 1, busqueda_id: int | None = None) -> list[str]:
    """Busca en Wallapop (más nuevos primero) y guarda/actualiza. Devuelve ids de anuncio."""
    fila = None
    if busqueda_id is not None:
        with conn() as c:
            fila = c.execute("select * from busquedas where id=%s", (busqueda_id,)).fetchone()
        if fila and nicho is None:
            nicho = fila["nicho"]
    return recorrer(keywords, nicho, busqueda_id, paginas, False, fila)["ids"]
