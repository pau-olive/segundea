"""Precio real por ficha y grado (tabla `precios`, una fila por ficha, grado y día).

Método (por ficha):
  1. Comparables: ventas detectadas de los últimos `ventana_dias` (peso × 0,5^(edad/30)),
     ventas propias (×1,5), eBay vendidos (medio peso). Sin duplicados (mismo vendedor+precio+grado
     o misma foto). Si hay pocas ventas, se añaden los precios PEDIDOS de los anuncios activos
     × descuento aprendido (pedido → vendido, 0,88 por defecto) con peso bajo, y baja la confianza.
  2. Por grado: si hay ≥ 5 ventas directas del grado se usan tal cual; si no, se usan todas las de
     la ficha convertidas con el factor entre grados (aprendido o A +10 %, C −15 %, D −40 % sobre B).
     '*' = todas las ventas llevadas a equivalente B.
  3. Atípicos fuera (MAD en escala log con z ≤ `atipicos_z`, IQR si la MAD es 0); mediana, media, p25/p40/p75.
     Con fuente de ventas, la mediana es la «prudente» (mediana_prudente): su cota baja a `z_mediana_ventas`
     errores típicos, porque oportunidades decide con ella (laboratorio 13/11).
  4. Curva precio → días: días = dias_mediana × (precio/mediana)^b (b aprendido por nicho o 6) y
     P(vender en 14 d) lognormal. `rapido` = precio para ~3 días, `maximo` = ~21 días.
  5. Back Market (si hay) hace de techo; eBay entra como comparable.
  6. Ajustes por extras (mandos, juegos, caja, batería) aprendidos por nicho con los residuos, o
     por defecto; se guardan con la media de extras de los comparables para que `estimar` ajuste.

Prudencia (auditoría 12/11, PS5 Slim «a 500–535 €» con comparables de 325–520 €):
  - Muestra limpia (limpiar_muestra): fuera baneadas/precintadas, capacidad distinta de la dominante y
    packs (2+ mandos, 2+ juegos, cascos, mando Edge…); si casi todo son packs, entran sin el valor de sus extras.
  - Subir de grado (A sacada de B) sin factor aprendido de ventas: solo `prudencia_subir_grado` de la subida.
  - Confianza (confianza_de): solo pedidos ⇒ «baja»; mixto ⇒ como mucho «media».
  - Se guarda la muestra en `ajustes.muestra` para que `estimar(excluir=…)` quite el propio anuncio.

Auditoría de precios 12/11 (PS5 Digital > con lector, fichas con 1–2 anuncios con cifras absurdas):
  - Fuera también tiendas/reacondicionados por el texto (es_profesional) y ediciones de coleccionista.
  - Atípicos quitados ANTES de la «mitad barata» (si no, un cebo a 70 € arrastraba la mitad barata).
  - Respaldo de fichas con < 5 comparables y coherencia entre variantes y grados: ver `coherencia.py`.
    Se calculan siempre todas las fichas (la coherencia necesita las hermanas); se escriben solo las pedidas.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone
from statistics import NormalDist
from zoneinfo import ZoneInfo

from ..db import conn
from . import config
from .coherencia import ajustar as ajustar_coherencia
from .estadistica import (ajustar_elasticidad, cuantil, dias_para, media, mediana, prob_en,
                          quitar_atipicos, ratio_para_dias, redondear_precio)

MADRID = ZoneInfo("Europe/Madrid")
RATIOS_CURVA = (0.8, 0.85, 0.9, 0.95, 1.0, 1.05, 1.1, 1.2, 1.3)


# ───────────── utilidades ─────────────

def valor_extra(clave: str, extras: dict | None, nicho: str | None, por_defecto: bool = True):
    """Valor numérico de un extra; None si no aplica. Con `por_defecto`, lo que falta toma el valor
    típico (1 mando en consolas, 0 juegos, sin caja)."""
    extras = extras or {}
    v = extras.get(clave)
    if v is None:
        if not por_defecto:
            return None
        return {"mandos": 1 if nicho == "consolas" else None, "juegos": 0, "caja": 0}.get(clave)
    try:
        if clave == "caja":
            return 1.0 if (v is True or str(v).lower() in ("1", "true", "si", "sí")) else 0.0
        x = float(v if not isinstance(v, (list, dict)) else len(v))
    except (TypeError, ValueError):
        return None
    if clave in config.EXTRAS_TOPES:
        x = min(x, config.EXTRAS_TOPES[clave])
    if clave == "bateria" and not (0 < x <= 100):
        return None
    return x


def _titulo_clave(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def _decay(fecha, ahora, vida_media):
    if not fecha:
        return 1.0
    edad = max((ahora - fecha).total_seconds() / 86400, 0)
    return 0.5 ** (edad / vida_media)


def _confianza(n: int) -> str:
    return "alta" if n >= 15 else "media" if n >= 5 else "baja"


def _bajar(conf: str) -> str:
    return {"alta": "media", "media": "baja", "baja": "baja"}[conf]


def confianza_de(fuente: str | None, n_comp: int, n_ventas: float, bajar_por_grado: bool = False) -> str:
    """Confianza del precio según de dónde sale (regla de Pau: manda lo que SE VENDE).
      'pedidos' (ni una venta, solo lo que se pide) ⇒ siempre «baja»: no se recomienda comprar con eso.
      'mixto'   (pocas ventas + pedidos)            ⇒ como mucho «media» (un nivel por debajo de su nº).
      'ventas' / 'ventas_ajustadas'                 ⇒ por nº de ventas; un nivel menos si el grado se
                                                      convierte con un factor que no sale de ventas."""
    if fuente == "pedidos":
        return "baja"
    if fuente == "mixto":
        return _bajar(_confianza(n_comp))
    conf = _confianza(int(n_ventas))
    return _bajar(conf) if bajar_por_grado else conf


# ───────────── comparables contaminados ─────────────

_RE_PACK = re.compile(config.PACK_TITULO, re.I)
_RE_EXCLUIR = re.compile(config.EXCLUIR_TITULO, re.I)


def es_excluido(it: dict) -> bool:
    """Consola baneada, precintada/sin abrir…: no es comparable con una usada normal."""
    return bool(it.get("titulo") and _RE_EXCLUIR.search(it["titulo"]))


def es_pack(it: dict, nicho: str | None) -> bool:
    """Extras muy por encima de lo normal (2+ mandos, 2+ juegos, cascos, volante, teclado, mando Edge…)."""
    extras = it.get("extras") or {}
    for clave, umbral in config.PACK_UMBRAL.get(nicho or "", {}).items():
        x = valor_extra(clave, extras, nicho, por_defecto=False)
        if x is not None and x >= umbral:
            return True
    acc = extras.get("accesorios")
    if isinstance(acc, list) and config.PACK_ACCESORIOS & {str(a).lower() for a in acc}:
        return True
    return bool(it.get("titulo") and _RE_PACK.search(it["titulo"]))


def exceso_extras(extras: dict | None, nicho: str | None, coef: dict) -> float:
    """Fracción del precio que suman los extras POR ENCIMA de lo típico (1 mando, 0 juegos, sin caja)."""
    d = 0.0
    for k, cf in coef.items():
        x = valor_extra(k, extras, nicho, por_defecto=False)
        tipico = valor_extra(k, {}, nicho)
        if x is None or tipico is None or cf <= 0:
            continue
        d += cf * max(0.0, x - tipico)
    return min(d, config.AJUSTE_EXTRAS_MAX)


def _capacidad(it: dict):
    v = (it.get("extras") or {}).get("almacenamiento_gb")
    try:
        return int(round(float(v))) if v not in (None, "", 0) else None
    except (TypeError, ValueError):
        return None


# Nuevo / sin abrir: se pide a precio de tienda. No es comparable con un usado (inflaba la PS5 Pro a 900 €).
_RE_NUEVO = re.compile(r"\b(sin abrir|sin estrenar|a estrenar|precintad[oa]s?|sellad[oa]|nuev[oa] (a estrenar|sin abrir|con factura de compra)|"
                       r"(?<!como )(?<!casi )nuev[oa]s?(?=$|\s*[/+,(-])|^nuev[oa]s?\b)", re.I)


# Tiendas / compraventas / reacondicionados que publican como particulares: precio de tienda, no de segunda mano.
_RE_PROFESIONAL = re.compile(
    r"tienda f[ií]sica|somos (una )?tienda|nuestra tienda|nuestra web|nuestra p[aá]gina web|compra ?venta|compro ?oro|"
    r"iva incluido|factura con iva|precio con iva|iva no incluido|garant[ií]a de (6|12|18|24) meses|garant[ií]a de (1|un) a[nñ]o de tienda|"
    r"cash converters|instant cash|\bcex\b|reacondicionad[oa]|refurbished|producto revisado por nuestros t[eé]cnicos", re.I)
_RE_CODIGO_TIENDA = re.compile(r"^\s*[a-z]{0,3}\d{5,}-\d\b", re.I)      # "E594300-0 CONSOLA PS5…"


def es_profesional(it: dict) -> bool:
    t = it.get("titulo") or ""
    return bool(_RE_CODIGO_TIENDA.search(t) or _RE_PROFESIONAL.search(t) or
                _RE_PROFESIONAL.search((it.get("descripcion") or "")[:1500]))


def es_nuevo(it: dict) -> bool:
    if (it.get("condicion") or "") in ("new", "un_opened"):
        return True
    return bool(it.get("titulo") and _RE_NUEVO.search(it["titulo"].strip()))


def mitad_barata(items: list[dict], minimo: int = 6, corte_cuantil: float = 0.5) -> list[dict]:
    """Sesgo de supervivencia: en Wallapop lo barato se vende en horas y desaparece; lo que queda a la vista es,
    sobre todo, lo que está caro y no sale. Sin ventas reales, el valor se toma de la mitad barata de lo que se
    pide (su mediana ≈ p25 de lo pedido). Con pocos anuncios no se recorta.
    `corte_cuantil` (laboratorio de precios): 0,5 = la mitad barata; 0,4 = el 40 % más barato…"""
    if len(items) < minimo:
        return items
    orden = sorted(items, key=lambda x: x["precio_g"])
    corte = orden[int((len(orden) - 1) * corte_cuantil)]["precio_g"]
    return [x for x in orden if x["precio_g"] <= corte]


def limpiar_muestra(items: list[dict], nicho: str | None, coef: dict, p: dict) -> tuple[list[dict], dict]:
    """Quita de la muestra lo que no es comparable con el producto «normal» de la ficha:
      - baneadas / precintadas (título),
      - capacidad distinta de la dominante (825 GB entre las de 1 TB, 256 GB entre las de 128 GB),
      - packs: fuera si quedan ≥ `min_sin_pack` sin pack; si no, normalizados (precio sin el valor de sus
        extras de más) y con menos peso.
    Devuelve (items, resumen de lo quitado) para dejar constancia en `precios.ajustes`."""
    info = {"excluidos": 0, "nuevos": 0, "profesionales": 0, "otra_capacidad": 0, "packs_fuera": 0,
            "packs_normalizados": 0}
    res = []
    for it in items:
        if es_excluido(it):
            info["excluidos"] += 1
        elif it.get("nuevo"):
            info["nuevos"] += 1
        elif it.get("tipo") != "propia" and es_profesional(it):
            info["profesionales"] += 1
        else:
            res.append(it)
    caps: dict = {}
    for it in res:
        c = _capacidad(it)
        if c is not None:
            caps[c] = caps.get(c, 0) + 1
    if caps:
        dom, n_dom = max(caps.items(), key=lambda kv: kv[1])
        if n_dom >= p["capacidad_min_n"] and n_dom >= p["capacidad_min_frac"] * sum(caps.values()):
            antes = len(res)
            res = [it for it in res if _capacidad(it) in (None, dom)]
            info["otra_capacidad"] = antes - len(res)
    packs = [it for it in res if es_pack(it, nicho)]
    if packs:
        sueltos = [it for it in res if not es_pack(it, nicho)]
        if len(sueltos) >= p["min_sin_pack"]:
            res = sueltos
            info["packs_fuera"] = len(packs)
        else:
            ids = {id(it) for it in packs}
            nuevos = []
            for it in res:
                if id(it) in ids:
                    exc = exceso_extras(it.get("extras"), nicho, coef)
                    it = {**it, "precio": it["precio"] / (1 + exc), "w": it["w"] * p["peso_pack_normalizado"],
                          "pack": True}
                    info["packs_normalizados"] += 1
                nuevos.append(it)
            res = nuevos
    return res, info


# ───────────── carga ─────────────

def _cargar(c, p, ahora):
    desde = ahora - timedelta(days=p["ventana_dias"])
    fichas = {r["id"]: r for r in c.execute("select id, nicho, nombre, clave, marca, modelo, variante from fichas")}
    ventas = c.execute("""
        select v.anuncio_id id, v.ficha_id, v.grado, v.precio, v.peso, v.motivo, v.dias, v.fecha, v.propia,
               a.extras, a.vendedor_id, a.foto_hash, a.titulo, a.condicion, a.descripcion
        from ventas v join anuncios a on a.id = v.anuncio_id
        where v.ficha_id is not null and v.peso > 0 and v.fecha >= %s""", (desde,)).fetchall()
    activos = c.execute("""
        select id, ficha_id, grado, precio, extras, vendedor_id, foto_hash, titulo, publicado_en, estado, republicado_de,
               condicion, descripcion
        from anuncios where ficha_id is not null and estado in ('activo','reservado') and plataforma <> 'propia'
          and problemas = '[]'::jsonb and precio >= 1""").fetchall()
    tiendas = {(r["vendedor_id"], r["ficha_id"]) for r in c.execute("""
        select vendedor_id, ficha_id from anuncios
        where vendedor_id is not null and ficha_id is not null and plataforma <> 'propia'
        group by 1, 2 having count(*) >= %s""", (p["tienda_misma_ficha"],))}
    activos = filtrar_tiendas(activos, tiendas, p)
    externos = c.execute("""
        select id, fuente, ficha_id, grado, precio, vendido, fecha, visto_en from externos
        where ficha_id is not null and ((fuente = 'ebay_vendido' and coalesce(fecha, visto_en) >= %s)
               or (fuente = 'backmarket' and visto_en >= %s))""",
                         (ahora - timedelta(days=max(90, p["ventana_dias"])), ahora - timedelta(days=14))).fetchall()
    return fichas, ventas, activos, externos


def filtrar_tiendas(activos: list, tiendas: set, p: dict) -> list:
    """Fuera los anuncios de tiendas: vendedor con muchos de la misma ficha (`tiendas`) o con el mismo título repetido."""
    por_titulo: dict = {}
    for a in activos:
        k = (a["vendedor_id"], _titulo_clave(a["titulo"]))
        por_titulo[k] = por_titulo.get(k, 0) + 1
    return [a for a in activos if (a["vendedor_id"], a["ficha_id"]) not in tiendas
            and por_titulo.get((a["vendedor_id"], _titulo_clave(a["titulo"])), 0) < p["tienda_mismo_titulo"]]


def _flujo(c, p, ahora) -> tuple[dict, dict, dict]:
    """Datos para las ventas aproximadas (mercado estable: lo que entra ≈ lo que sale).
    Devuelve (seguimiento, llegadas, tasa):
      seguimiento[nicho] = días que lleva el radar siguiendo ese nicho (para saber cuándo mandan las ventas reales)
      llegadas[(ficha_id, grado)] = anuncios nuevos AL DÍA (sin republicados, sin repetidos de un mismo vendedor
                                    con el mismo título, sin averiados ni precios absurdos). Solo existe la clave si
                                    la ficha tiene alguna búsqueda con ventana suficiente (si no, «no se sabe», no 0).
      tasa[nicho] = parte de los anuncios que salen que acaban vendidos (aprendida de las ventas reales o por defecto).
    El radar pide «lo más nuevo primero» y pagina hacia atrás: desde el anuncio más antiguo que alcanzó cada búsqueda
    tiene TODOS los publicados después. Cada búsqueda se mide con su propia ventana (tope 30 días, mínimo
    `min_horas_observacion`). Lo que se vendió antes de la primera pasada no se ve: al principio peca de baja."""
    seguimiento = {r["nicho"]: (ahora - r["ini"]).total_seconds() / 86400 for r in c.execute(
        "select nicho, min(primera_vez) ini from anuncios where plataforma <> 'propia' group by 1") if r["ini"]}
    ventana = {}
    for r in c.execute("""select busqueda_id, min(publicado_en) desde from anuncios
                          where plataforma <> 'propia' and busqueda_id is not null and publicado_en is not null
                          group by 1"""):
        desde = max(r["desde"], ahora - timedelta(days=30))
        dias = (ahora - desde).total_seconds() / 86400
        if dias * 24 >= p["min_horas_observacion"]:
            ventana[r["busqueda_id"]] = (desde, dias)
    llegadas: dict = {}
    vistos: set = set()
    for a in c.execute("""
        select ficha_id, grado, vendedor_id, titulo, publicado_en, busqueda_id, republicado_de, problemas, precio, estado
        from anuncios
        where plataforma <> 'propia' and ficha_id is not null and busqueda_id is not null
          and publicado_en is not null and publicado_en <= %s and publicado_en >= %s
        order by publicado_en""", (ahora, ahora - timedelta(days=30))):
        v = ventana.get(a["busqueda_id"])
        if not v:
            continue
        g = a["grado"] or "B"
        llegadas.setdefault((a["ficha_id"], g), [0.0, 0])      # [al día, nº de anuncios]; cubierta ⇒ 0 es 0 de verdad
        if (a["publicado_en"] < v[0] or a["republicado_de"] is not None or a["problemas"] not in ([], None)
                or float(a["precio"] or 0) < 1 or a["estado"] == "descartado"):
            continue
        k = (a["vendedor_id"], a["ficha_id"], _titulo_clave(a["titulo"]))
        if k in vistos:
            continue
        vistos.add(k)
        llegadas[(a["ficha_id"], g)][0] += 1.0 / v[1]
        llegadas[(a["ficha_id"], g)][1] += 1
    tasa = {}
    for r in c.execute("""
        select a.nicho, count(*) salidas, coalesce(sum(v.peso), 0) vendidas
        from anuncios a left join ventas v on v.anuncio_id = a.id and not v.propia
        where a.plataforma <> 'propia' and a.estado in ('vendido', 'desaparecido') and a.fin_en >= %s
        group by 1""", (ahora - timedelta(days=60),)):
        if seguimiento.get(r["nicho"], 0) >= 14 and r["salidas"] >= 20:
            tasa[r["nicho"]] = min(0.9, max(0.2, float(r["vendidas"]) / r["salidas"]))
    return seguimiento, llegadas, tasa


def _texto_clave(it: dict) -> str | None:
    """Título + descripción normalizados (para ver si dos anuncios del mismo vendedor son el mismo texto)."""
    t = f"{it.get('titulo') or ''} {it.get('descripcion') or ''}".lower()
    t = re.sub(r"[^a-z0-9áéíóúñü]+", " ", t).strip()
    return t[:500] if len(t) >= 20 else None


def _deduplicar(items: list[dict]) -> list[dict]:
    """El mismo objeto una sola vez (me quedo con el más reciente):
      - mismo vendedor + mismo precio + mismo grado,
      - mismo vendedor + mismo texto (título y descripción) aunque cambie el precio (auditoría 12/11: «PS5 Slim
        con su factura» publicada dos veces a 320 y 325 € por el mismo vendedor contaba como dos comparables),
      - misma foto."""
    vistos, textos, fotos, salida = set(), set(), set(), []
    for it in sorted(items, key=lambda x: x.get("fecha") or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
        if it["tipo"] in ("ebay",):
            salida.append(it)
            continue
        k = (it.get("vendedor"), round(it["precio"]), it.get("grado")) if it.get("vendedor") else None
        tx = _texto_clave(it)
        kt = (it.get("vendedor"), tx) if it.get("vendedor") and tx else None
        if (k and k in vistos) or (kt and kt in textos) or (it.get("foto") and it["foto"] in fotos):
            continue
        if k:
            vistos.add(k)
        if kt:
            textos.add(kt)
        if it.get("foto"):
            fotos.add(it["foto"])
        salida.append(it)
    return salida


# ───────────── aprendizaje global (por nicho) ─────────────

def _medianas_grupo(items, minimo=3):
    g: dict = {}
    for it in items:
        g.setdefault((it["ficha_id"], it.get("grado") or "B"), []).append((it["precio"], it["w"]))
    return {k: mediana(v) for k, v in g.items() if len(v) >= minimo}


def _aprender_grados(items_por_nicho: dict, origen: str) -> dict:
    """Factor de cada grado respecto a B, por nicho: mediana de los cocientes ficha a ficha."""
    salida = {}
    for nicho, items in items_por_nicho.items():
        med = _medianas_grupo(items)
        res = {"B": 1.0}
        fuente = {"B": "base"}
        for g in ("A", "C", "D"):
            cocientes = [med[(f, g)] / med[(f, "B")] for (f, gg) in med if gg == g and (f, "B") in med and med[(f, "B")]]
            d = config.FACTOR_GRADO_DEFECTO[g]
            if len(cocientes) >= 3:
                aprendido = sorted(cocientes)[len(cocientes) // 2]
                k = len(cocientes) / (len(cocientes) + (5 if origen == "ventas" else 10))
                res[g] = round(k * aprendido + (1 - k) * d, 4)
                fuente[g] = f"aprendido_{origen}({len(cocientes)})"
            else:
                res[g] = d
                fuente[g] = "defecto"
        salida[nicho] = (res, fuente)
    return salida


def _aprender_extras(items_por_nicho: dict) -> dict:
    """Coeficiente (fracción del precio por unidad) de cada extra, por nicho, con los residuos
    precio/mediana(ficha,grado) − 1. Mezcla con el defecto según nº de datos."""
    salida = {}
    for nicho, items in items_por_nicho.items():
        med = _medianas_grupo(items, minimo=4)
        defecto = config.EXTRAS_DEFECTO.get(nicho, {})
        coef, fuente = {}, {}
        for clave, d in defecto.items():
            pts = []
            for it in items:
                m = med.get((it["ficha_id"], it.get("grado") or "B"))
                x = valor_extra(clave, it.get("extras"), nicho)
                if m and x is not None:
                    pts.append((x, it["precio"] / m - 1, it["w"]))
            ok = False
            if len(pts) >= 10:
                W = sum(w for *_, w in pts)
                mx = sum(x * w for x, _, w in pts) / W
                my = sum(y * w for _, y, w in pts) / W
                sxx = sum(w * (x - mx) ** 2 for x, _, w in pts)
                if sxx > 1e-3 * W:
                    b = sum(w * (x - mx) * (y - my) for x, y, w in pts) / sxx
                    lim = 0.05 if clave == "bateria" else 0.5
                    b = max(-lim, min(lim, b))
                    k = len(pts) / (len(pts) + 30)
                    coef[clave] = round(k * b + (1 - k) * d, 5)
                    fuente[clave] = f"aprendido({len(pts)})"
                    ok = True
            if not ok:
                coef[clave] = d
                fuente[clave] = "defecto"
        salida[nicho] = (coef, fuente)
    return salida


def _aprender_descuento(ventas_items, pedidos_items, defecto) -> tuple[float, str]:
    mv = _medianas_grupo([v for v in ventas_items if v["peso"] >= 0.6], minimo=5)
    mp = _medianas_grupo(pedidos_items, minimo=5)
    r = sorted(mv[k] / mp[k] for k in mv if k in mp and mp[k])
    if len(r) < 3:
        return defecto, "defecto"
    k = len(r) / (len(r) + 10)
    d = k * r[len(r) // 2] + (1 - k) * defecto
    return round(max(0.6, min(1.0, d)), 4), f"aprendido({len(r)})"


# ───────────── cálculo por grupo ─────────────

def _estadisticos(muestra: list[dict]):
    pares = [(it["precio_g"], it["w"]) for it in muestra]
    return {"mediana": mediana(pares), "media": media(pares), "p25": cuantil(pares, 0.25),
            "p40": cuantil(pares, 0.40), "p75": cuantil(pares, 0.75)}


def n_efectivo(pesos) -> float:
    """Tamaño efectivo de una muestra ponderada (Kish): (Σw)² / Σw²."""
    w = [float(x) for x in pesos if x and float(x) > 0]
    return sum(w) ** 2 / sum(x * x for x in w) if w else 0.0


def cuantil_prudente(n_ef: float, z: float) -> float:
    """Cuantil que hace de «mediana prudente» con n_ef ventas: la cota baja (a z errores típicos) de la mediana.
    El error típico de la mediana es ≈ 1,2533·σ/√n, y en una muestra ~normal el valor mediana − z·EE cae en el
    cuantil Φ(−z·1,2533/√n): con 5 ventas y z = 0,5 ⇒ cuantil 0,39; con 20 ⇒ 0,44; con 100 ⇒ 0,475.
    Sale de la propia muestra (no supone una dispersión): con ventas muy parecidas apenas baja."""
    if z <= 0 or n_ef <= 0:
        return 0.5
    return NormalDist().cdf(-z * 1.2533 / math.sqrt(max(1.0, n_ef)))


def mediana_prudente(st: dict, pares: list[tuple[float, float]], z: float) -> float | None:
    """Laboratorio 13/11: con fuente de VENTAS, oportunidades decide con la mediana tal cual; con 5–15 ventas muy
    dispersas la mediana se va arriba por azar (sobrevaloradas: 21–36 %). Se usa la cota baja de la mediana.
    Modifica `st` (mediana y, si hace falta, p40/p25 para que sigan ≤ mediana) y devuelve el cuantil usado."""
    if z <= 0 or not pares or st.get("mediana") is None:
        return None
    q = cuantil_prudente(n_efectivo(w for _, w in pares), z)
    x = cuantil(pares, q)
    if x is None or x >= st["mediana"]:
        return round(q, 4)
    st["mediana"] = x
    for k in ("p40", "p25"):
        if st.get(k) is not None and st[k] > x:
            st[k] = x
    return round(q, 4)


def recalcular(ficha_id: int | None = None, ahora: datetime | None = None, *, parametros: dict | None = None,
               datos: dict | None = None, escribir: bool = True):
    """Calcula y escribe `precios` de hoy para esa ficha (o todas). Devuelve nº de filas escritas.
    `ahora` solo para pruebas y para recalcular una muestra antigua.
    Puntos de inyección del laboratorio (scripts/laboratorio_precios.py), sin efecto en el uso normal:
      `parametros` sobrescribe los de config; `datos` = {"fichas","ventas","activos","externos","seguimiento",
      "llegadas","tasa"} ya cargados (no se lee la base); `escribir=False` no toca la base y devuelve las filas
      {(ficha_id, grado): fila} (precios sin redondear)."""
    # con `datos` (laboratorio) no se toca la base: los parámetros base vienen en datos["parametros_base"]
    p = dict(datos.get("parametros_base") or config.PARAMETROS_DEFECTO) if datos is not None else config.parametros()
    p.update(parametros or {})
    ahora = ahora or datetime.now(timezone.utc)
    hoy = ahora.astimezone(MADRID).date()
    if datos is None:
        with conn() as c:
            fichas, ventas, activos, externos = _cargar(c, p, ahora)
            seguimiento, llegadas, tasa_nicho = _flujo(c, p, ahora)
    else:
        fichas, ventas, activos, externos = datos["fichas"], datos["ventas"], datos["activos"], datos["externos"]
        seguimiento, llegadas, tasa_nicho = datos["seguimiento"], datos["llegadas"], datos["tasa"]
    z_atip = p.get("atipicos_z", 2.5)
    if not fichas:
        return {} if not escribir else 0
    nicho_de = {f: r["nicho"] for f, r in fichas.items()}

    # comparables normalizados
    v_items = []
    for v in ventas:
        w = float(v["peso"]) * _decay(v["fecha"], ahora, p["vida_media_dias"])
        if v["propia"]:
            w *= p["peso_propia"]
        v_items.append({"id": v["id"], "tipo": "propia" if v["propia"] else "venta", "ficha_id": v["ficha_id"],
                        "grado": v["grado"], "precio": float(v["precio"]), "w": w, "peso": float(v["peso"]),
                        "fecha": v["fecha"], "dias": float(v["dias"]) if v["dias"] is not None else None,
                        "extras": v["extras"], "vendedor": v["vendedor_id"], "foto": v["foto_hash"],
                        "titulo": v["titulo"], "descripcion": v["descripcion"], "nuevo": es_nuevo(v)})
    for e in externos:
        if e["fuente"] == "ebay_vendido" and e["vendido"] is not False:
            f = e["fecha"] or e["visto_en"]
            v_items.append({"id": f"externo:{e['id']}", "tipo": "ebay", "ficha_id": e["ficha_id"], "grado": e["grado"],
                            "precio": float(e["precio"]), "w": p["peso_ebay"] * _decay(f, ahora, p["vida_media_dias"]),
                            "peso": p["peso_ebay"], "fecha": f, "dias": None, "extras": {}, "vendedor": None, "foto": None})
    p_items = [{"id": a["id"], "tipo": "pedido", "ficha_id": a["ficha_id"], "grado": a["grado"],
                "precio": float(a["precio"]), "w": p["peso_pedido"], "peso": p["peso_pedido"],
                "fecha": a["publicado_en"], "dias": None, "extras": a["extras"], "vendedor": a["vendedor_id"],
                "foto": a["foto_hash"], "titulo": a["titulo"], "descripcion": a["descripcion"], "nuevo": es_nuevo(a),
                # lleva mucho sin venderse (o se ha republicado): a ese precio no sale
                "viejo": a["republicado_de"] is not None or (a["publicado_en"] is not None and
                         (ahora - a["publicado_en"]).total_seconds() > p["pedido_viejo_dias"] * 86400)}
               for a in activos]
    techo = {}
    for e in externos:
        if e["fuente"] == "backmarket":
            k = (e["ficha_id"], e["grado"])
            techo[k] = min(techo.get(k, math.inf), float(e["precio"]))

    def por_nicho(items):
        d: dict = {}
        for it in items:
            d.setdefault(nicho_de.get(it["ficha_id"]), []).append(it)
        return d

    ventas_reales = [v for v in v_items if v["tipo"] != "ebay"]
    grados_v = _aprender_grados(por_nicho(ventas_reales), "ventas")
    grados_p = _aprender_grados(por_nicho(p_items), "pedidos")
    extras_coef = _aprender_extras(por_nicho(ventas_reales + p_items) if len(ventas_reales) < 50
                                   else por_nicho(ventas_reales))
    descuento, fuente_desc = _aprender_descuento(ventas_reales, p_items, p["descuento_pedido"])
    elasticidad = {}
    for nicho, items in por_nicho(ventas_reales).items():
        med = _medianas_grupo(items, minimo=4)
        pts = [(it["precio"] / med[(it["ficha_id"], it.get("grado") or "B")], it["dias"], it["w"])
               for it in items if it["dias"] is not None and (it["ficha_id"], it.get("grado") or "B") in med]
        elasticidad[nicho] = ajustar_elasticidad(pts, p["elasticidad_defecto"])

    def factores(nicho):
        fv, sv = grados_v.get(nicho, (None, None))
        fp, sp = grados_p.get(nicho, (None, None))
        res, src = dict(config.FACTOR_GRADO_DEFECTO), {g: "defecto" for g in config.GRADOS}
        src["B"] = "base"
        for g in ("A", "C", "D"):
            if sv and sv[g] != "defecto":
                res[g], src[g] = fv[g], sv[g]
            elif sp and sp[g] != "defecto":
                res[g], src[g] = fp[g], sp[g]
        return res, src

    # todas: la coherencia entre variantes necesita las hermanas; luego solo se escribe lo pedido
    objetivo = list(fichas)
    if datos is not None and datos.get("solo_fichas") is not None:
        objetivo = [f for f in objetivo if f in datos["solo_fichas"]]      # laboratorio: solo las que hacen falta
    vf: dict = {}
    for it in v_items:
        vf.setdefault(it["ficha_id"], []).append(it)
    pf: dict = {}
    for it in p_items:
        pf.setdefault(it["ficha_id"], []).append(it)

    filas: dict = {}
    for fid in objetivo:
        if fid not in fichas:
            continue
        nicho = nicho_de[fid]
        fac, fac_src = factores(nicho)
        coef, coef_src = extras_coef.get(nicho, (dict(config.EXTRAS_DEFECTO.get(nicho, {})),
                                                 {k: "defecto" for k in config.EXTRAS_DEFECTO.get(nicho, {})}))
        b, sigma, b_src = elasticidad.get(nicho, (p["elasticidad_defecto"], 0.9, "defecto"))
        vs, limpieza_v = limpiar_muestra(_deduplicar(vf.get(fid, [])), nicho, coef, p)
        ps, limpieza_p = limpiar_muestra(_deduplicar(pf.get(fid, [])), nicho, coef, p)
        limpieza = {k: limpieza_v[k] + limpieza_p[k] for k in limpieza_v}
        if not vs and not ps:
            continue
        n_ventas_total = sum(1 for v in vs if v["tipo"] != "ebay") + 0.5 * sum(1 for v in vs if v["tipo"] == "ebay")
        dias_todos = [(v["dias"], v["w"]) for v in vs if v["dias"] is not None]

        for g in ("*",) + config.GRADOS:
            objetivo_g = "B" if g == "*" else g

            def de_ventas(gg):
                s = fac_src.get(gg, "defecto")
                return s == "base" or s.startswith("aprendido_ventas")

            def convertir(items, extra_factor=1.0):
                out = []
                for it in items:
                    origen = it.get("grado") or "B"
                    ratio = fac[objetivo_g] / fac[origen]
                    if ratio > 1 and not (de_ventas(objetivo_g) and de_ventas(origen)):
                        # subir de grado sin datos de ventas que lo respalden: solo una parte (no inflar la A)
                        ratio = 1 + (ratio - 1) * p["prudencia_subir_grado"]
                    out.append({**it, "precio_g": it["precio"] * extra_factor * ratio})
                return out

            directas = [v for v in vs if (v.get("grado") or "B") == objetivo_g] if g != "*" else []
            n_dir = sum(1 for v in directas if v["tipo"] != "ebay") + 0.5 * sum(1 for v in directas if v["tipo"] == "ebay")
            recortados = 0          # anuncios caros apartados por mitad_barata: cuentan como observados
            if g != "*" and n_dir >= p["min_comparables_directos"]:
                muestra, fuente = convertir(directas), "ventas"
            elif n_ventas_total >= p["min_ventas_solo"]:
                # hay ventas: los anuncios que siguen en venta NO cuentan para el valor
                muestra, fuente = convertir(vs), ("ventas" if g == "*" else "ventas_ajustadas")
            else:
                frescos = [x for x in ps if not x.get("viejo")]
                pedidos_g = convertir(frescos if len(frescos) >= 3 else ps, descuento)
                # atípicos antes de partir por la mitad: un cebo (S23 «a 70 €») no puede tirar de la mitad barata
                pedidos_g = quitar_atipicos(pedidos_g, valor=lambda x: x["precio_g"], peso=lambda x: x["w"], z_max=z_atip)
                baratos = mitad_barata(pedidos_g, corte_cuantil=p.get("mitad_barata_cuantil", 0.5))
                recortados = len(pedidos_g) - len(baratos)
                muestra = convertir(vs) + baratos
                fuente = "pedidos" if not vs else "mixto"
            muestra = quitar_atipicos(muestra, valor=lambda x: x["precio_g"], peso=lambda x: x["w"], z_max=z_atip)
            if not muestra:
                continue
            st = _estadisticos(muestra)
            mediana_muestra = st["mediana"]
            q_prudente = None
            if fuente in ("ventas", "ventas_ajustadas"):
                q_prudente = mediana_prudente(st, [(m["precio_g"], m["w"]) for m in muestra],
                                              p.get("z_mediana_ventas", 0.0))
            n_comp = len(muestra) + recortados
            n_v = sum(1 for m in muestra if m["tipo"] in ("venta", "propia")) + 0.5 * sum(1 for m in muestra if m["tipo"] == "ebay")
            bajar_por_grado = fuente == "ventas_ajustadas" and fac_src.get(objetivo_g, "defecto") == "defecto"
            conf = confianza_de(fuente, n_comp, n_v, bajar_por_grado)

            # Regla de Pau también con pocas ventas: si ya hay ≥ 2 ventas reales (mismo producto, ya convertidas al
            # grado), el valor nunca pasa de la venta más alta; lo que se pide no puede subirlo por encima de lo vendido.
            techo_ventas = None
            # todas las ventas reales del producto (ya limpias de nuevos/packs), convertidas a este grado
            ventas_m = [m["precio_g"] for m in convertir(vs) if m["tipo"] in ("venta", "propia")]
            if fuente == "mixto" and len(ventas_m) >= p["min_ventas_techo"]:
                techo_ventas = max(ventas_m)
                for k in ("mediana", "media", "p25", "p40", "p75"):
                    if st[k] and st[k] > techo_ventas:
                        st[k] = techo_ventas

            # techo Back Market
            bm = techo.get((fid, g if g != "*" else "B"), techo.get((fid, None)))
            recortado = False
            if bm and bm < math.inf:
                for k in ("mediana", "media", "p25", "p40", "p75"):
                    if st[k] and st[k] > bm:
                        st[k], recortado = bm, True

            # ritmo
            hace30 = ahora - timedelta(days=30)
            reales_g = [v for v in (vs if g == "*" else [v for v in vs if (v.get("grado") or "B") == objetivo_g])
                        if v["tipo"] in ("venta", "propia")]
            ventas_mes_reales = round(sum(v["peso"] for v in reales_g if v["fecha"] and v["fecha"] >= hace30), 2)
            # ventas aproximadas: nuevos al día × parte que se vende (mercado estable: entra ≈ sale)
            tasa = tasa_nicho.get(nicho, p["tasa_venta_defecto"])
            claves = [k for k in llegadas if k[0] == fid] if g == "*" else [(fid, objetivo_g)]
            claves = [k for k in claves if k in llegadas]
            llegadas_dia = round(sum(llegadas[k][0] for k in claves), 3) if claves else None
            n_llegadas = sum(llegadas[k][1] for k in claves)
            # confianza de la aproximación: pocos anuncios nuevos detrás ⇒ la cifra es casi azar
            conf_ventas = "alta" if n_llegadas >= 30 else ("media" if n_llegadas >= 10 else "baja")
            ventas_mes_est = round(llegadas_dia * 30 * tasa, 2) if llegadas_dia is not None else None
            fiable = seguimiento.get(nicho, 0) >= p["dias_seguimiento_fiable"]
            if fiable or ventas_mes_est is None or ventas_mes_reales >= ventas_mes_est:
                ventas_mes, fuente_ventas = ventas_mes_reales, "reales"
            else:
                ventas_mes, fuente_ventas = ventas_mes_est, "estimadas"
            dias_g = [(v["dias"], v["w"]) for v in reales_g if v["dias"] is not None]
            if len(dias_g) >= 3:
                dias_med = mediana(dias_g)
            elif len(dias_todos) >= 3:
                dias_med = mediana(dias_todos)
            else:
                dias_med = None
            dias_calc = max(dias_med if dias_med is not None else p["dias_defecto"], 0.5)
            activos_g = sum(1 for a in pf.get(fid, []) if g == "*" or (a.get("grado") or "B") == objetivo_g)
            rotacion = round(ventas_mes / activos_g, 3) if activos_g else None
            # días que tarda en salir un anuncio (ley de Little: stock / salidas al día); incluye los que nunca se venden
            # Solo cuando el radar ya ha visto el stock entero (≥ 30 días siguiendo el nicho); antes los activos
            # conocidos son solo los recientes y saldría un «se vende en medio día» falso.
            dias_venta_est = (round(min(180.0, activos_g / llegadas_dia), 1)
                              if fiable and llegadas_dia and activos_g else None)
            m1 = [(m["precio_g"], m["w"]) for m in muestra if m["tipo"] != "pedido" and m["fecha"] and m["fecha"] >= hace30]
            m0 = [(m["precio_g"], m["w"]) for m in muestra if m["tipo"] != "pedido" and m["fecha"]
                  and ahora - timedelta(days=60) <= m["fecha"] < hace30]
            tendencia = round(mediana(m1) / mediana(m0) - 1, 4) if len(m1) >= 3 and len(m0) >= 3 else None

            med = st["mediana"]
            curva = [{"precio": med * r, "dias": round(dias_para(r, dias_calc, b), 1),
                      "p14": round(prob_en(14, dias_para(r, dias_calc, b), sigma), 3)} for r in RATIOS_CURVA]
            rapido = med * max(0.7, min(1.0, ratio_para_dias(3, dias_calc, b)))
            maximo = med * max(1.0, min(1.45, ratio_para_dias(21, dias_calc, b)))
            # coherencia con lo observado: a p25 ya se vende rápido y por encima de p75 tarda
            if st["p25"]:
                rapido = max(rapido, 0.92 * st["p25"])
            if st["p75"]:
                maximo = max(maximo, st["p75"])
            if bm and bm < math.inf:
                maximo = min(maximo, bm)
                rapido = min(rapido, maximo)

            # media de extras de los comparables (para que estimar ajuste respecto a ella)
            base_extras = {}
            for k in coef:
                vals = [(valor_extra(k, m.get("extras"), nicho), m["w"]) for m in muestra]
                vals = [(x, w) for x, w in vals if x is not None]
                if vals:
                    base_extras[k] = round(media(vals), 3)
            ajustes = {f"grado:{gg}": round(med / fac[objetivo_g] * (fac[gg] - 1), 2) for gg in config.GRADOS if gg != "B"}
            ajustes.update({f"extra:{k}": round(med * v, 2) for k, v in coef.items()})
            ajustes["ventas_aprox"] = {"n_nuevos": n_llegadas, "tasa_venta": round(tasa, 3),
                                       "fuente_tasa": "aprendida" if nicho in tasa_nicho else "defecto",
                                       "confianza": conf_ventas if llegadas_dia is not None else None}
            ajustes.update({"factor_grado": fac, "fuente_grado": fac_src, "coef_extras": coef,
                            "fuente_extras": coef_src, "base_extras": base_extras,
                            "descuento_pedido": descuento, "fuente_descuento": fuente_desc,
                            "elasticidad": round(b, 3), "sigma_dias": round(sigma, 3), "fuente_elasticidad": b_src,
                            "dias_defecto": dias_med is None, "techo_backmarket": bm if bm and bm < math.inf else None,
                            "techo_ventas": techo_ventas,
                            # mediana prudente (ventas): cuantil usado y mediana de la muestra sin bajar
                            "cuantil_mediana": q_prudente, "mediana_muestra": round(mediana_muestra, 2),
                            "z_mediana_ventas": p.get("z_mediana_ventas", 0.0) if q_prudente is not None else None,
                            "recortado_backmarket": recortado, "n_ventas": n_v,
                            "bajar_por_grado": bajar_por_grado, "limpieza": limpieza,
                            # la muestra usada (id, precio llevado al grado, peso, tipo): `estimar(excluir=…)` la
                            # recalcula sin el propio anuncio de la oportunidad
                            "muestra": [[m["id"], round(m["precio_g"], 2), round(m["w"], 4), m["tipo"]]
                                        for m in muestra]})
            comparables = [m["id"] for m in sorted(muestra, key=lambda m: -m["w"])]   # todos los usados
            filas[(fid, g)] = {
                "ficha_id": fid, "grado": g, "fecha": hoy, **{k: st[k] for k in ("mediana", "media", "p25", "p40", "p75")},
                "rapido": rapido, "maximo": maximo, "n_comparables": n_comp, "ventas_mes": ventas_mes,
                "dias_mediana": round(dias_med, 1) if dias_med is not None else None, "activos": activos_g,
                "rotacion": rotacion, "tendencia": tendencia, "confianza": conf, "curva": curva, "ajustes": ajustes,
                "comparables": comparables, "fuente": fuente, "ventas_mes_reales": ventas_mes_reales,
                "ventas_mes_est": ventas_mes_est, "llegadas_dia": llegadas_dia, "dias_venta_est": dias_venta_est,
                "fuente_ventas": fuente_ventas}

    # respaldo de las fichas con pocos datos y coherencia entre variantes y grados (solo baja precios)
    ajustar_coherencia(filas, fichas)
    if not escribir:
        return filas
    filas = [_tupla(f) for (fid, _), f in filas.items() if ficha_id is None or fid == ficha_id]
    if filas:
        with conn() as c:
            c.cursor().executemany("""
                insert into precios (ficha_id, grado, fecha, mediana, media, p25, p40, p75, rapido, maximo,
                    n_comparables, ventas_mes, dias_mediana, activos, rotacion, tendencia, confianza, curva, ajustes,
                    comparables, fuente, ventas_mes_reales, ventas_mes_est, llegadas_dia, dias_venta_est,
                    fuente_ventas, calculado_en)
                values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,
                        %s,%s,%s,%s,%s,now())
                on conflict (ficha_id, grado, fecha) do update set mediana=excluded.mediana, media=excluded.media,
                    p25=excluded.p25, p40=excluded.p40, p75=excluded.p75, rapido=excluded.rapido, maximo=excluded.maximo,
                    n_comparables=excluded.n_comparables, ventas_mes=excluded.ventas_mes,
                    dias_mediana=excluded.dias_mediana, activos=excluded.activos, rotacion=excluded.rotacion,
                    tendencia=excluded.tendencia, confianza=excluded.confianza, curva=excluded.curva,
                    ajustes=excluded.ajustes, comparables=excluded.comparables, fuente=excluded.fuente,
                    ventas_mes_reales=excluded.ventas_mes_reales, ventas_mes_est=excluded.ventas_mes_est,
                    llegadas_dia=excluded.llegadas_dia, dias_venta_est=excluded.dias_venta_est,
                    fuente_ventas=excluded.fuente_ventas, calculado_en=now()""", filas)
    # Filas de HOY que ya no salen (la ficha se quedó sin comparables: re-normalizada, cebos marcados…): fuera.
    # Si no, se quedaba el precio viejo y `estimar` lo seguía usando (auditoría 12/11).
    hechas = [(f[0], f[1]) for f in filas]
    with conn() as c:
        c.execute("""delete from precios p where p.fecha = %s and (%s::int is null or p.ficha_id = %s::int)
                     and not ((p.ficha_id, p.grado) = any(
                         select x.f, x.g from unnest(%s::int[], %s::text[]) as x(f, g)))""",
                  (hoy, ficha_id, ficha_id, [h[0] for h in hechas], [h[1] for h in hechas]))
    return len(filas)


def _tupla(f: dict) -> tuple:
    """Fila (dict) → tupla para el insert, con el redondeo comercial."""
    for pt in f["curva"] or []:
        pt["precio"] = redondear_precio(pt["precio"])
    muestra = f["ajustes"].get("muestra") or []
    f["ajustes"]["muestra"] = [[m[0], round(float(m[1]), 2), round(float(m[2]), 4), m[3]] for m in muestra]
    return (f["ficha_id"], f["grado"], f["fecha"], *(redondear_precio(f[k]) for k in ("mediana", "media", "p25", "p40", "p75")),
            redondear_precio(f["rapido"]), redondear_precio(f["maximo"]), f["n_comparables"], f["ventas_mes"],
            f["dias_mediana"], f["activos"], f["rotacion"], f["tendencia"], f["confianza"], json.dumps(f["curva"]),
            json.dumps(f["ajustes"], default=str), json.dumps(f["comparables"]), f["fuente"], f["ventas_mes_reales"],
            f["ventas_mes_est"], f["llegadas_dia"], f["dias_venta_est"], f["fuente_ventas"])
