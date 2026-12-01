"""Puntuación de anuncios como oportunidades (parte con base de datos).

puntuar_pendientes()  → anuncios activos normalizados sin evaluar o con datos nuevos (también reputación nueva del
                        vendedor, tabla `vendedores`); caduca los que ya no están activos
puntuar(anuncio_id)   → escribe/actualiza la fila de `oportunidades` (o `oportunidades_descartes` con el motivo)
simular(...)          → mismo desglose para un precio de compra hipotético (botón «Tasar», asistente)
"""
from __future__ import annotations

import difflib
import json
import logging
import re
import time
from datetime import datetime, timezone

from ..db import conn
from . import calculo as K
from . import margenes as M

log = logging.getLogger("segundea.oportunidades")

DEFECTOS = {
    "zona": {"lat": 41.3874, "lon": 2.1686, "radio_km_mano": 30},
    "beneficio_min": 30, "beneficio_min_arreglo": 50, "rentabilidad_min": 0.20,
    "tope_articulo": 400, "gasto_max_dia": 500, "euro_hora": 12,
    "arreglo_max_coste": 15, "arreglo_max_min": 30, "comision_venta_pct": 0,
    "envio_medio": {"consolas": 7, "moviles": 5, "lego": 7}, "perdidas_pct": 0.08, "iva_rebu": True,
    # Protección Wallapop que paga el comprador al comprar CON envío (13/11: ~7,7 % en un caso real de la OCU;
    # sin tarifa oficial publicada ⇒ prudente 8 %, mínimo 1,69 €). En mano no se paga.
    "proteccion_compra_pct": 0.08, "proteccion_compra_min": 1.69,
    "material_medio": {"consolas": 1.5, "moviles": 1, "lego": 1.5},
    "envio_venta_medio": {"consolas": 0, "moviles": 0, "lego": 0},
    "horas_base": {"consolas": 0.5, "moviles": 0.5, "lego": 0.75},
    # ir a buscarlo cuando el vendedor no envía y está lejos (coche, ida y vuelta)
    "euro_km": 0.20, "velocidad_kmh": 80,
    # fuera de la península: envío de compra más caro y, desde Canarias/Ceuta/Melilla, aduana (IVA + DUA)
    "envio_extra_islas": {"baleares": 8, "canarias": 15, "ceuta_melilla": 15},
    "aduana_islas": {"iva": 0.21, "gestion": 15},
}
ESTADOS_VIVOS = ("nueva", "vista")          # los que el motor puede recalcular o caducar
MIN_COMPARABLES = 3   # por debajo no hay precio; con 3–4 sale como orientativa (confianza baja)
# Confianza baja con comparables suficientes (p. ej. el precio sale solo de anuncios en venta): la oportunidad
# se enseña como orientativa, con bandera 'confianza_baja', y su nota nunca pasa de aquí (no se recomienda
# comprar: queda por debajo del aviso de chollo y del «media» de la interfaz).
NOTA_MAX_CONFIANZA_BAJA = 40.0


SEGUIMIENTO_TIEMPOS_FIABLE = 30      # días siguiendo un nicho para fiarse del tiempo de venta
DIAS_VENTA_MIN_PROVISIONAL = 7.0
_seguimiento_cache: dict = {}


def _dias_seguimiento(c, nicho: str | None) -> float:
    """Días que lleva el radar siguiendo ese nicho (desde el primer anuncio visto). Cacheado 1 h."""
    import time
    k = nicho or ""
    hit = _seguimiento_cache.get(k)
    if hit and time.monotonic() - hit[0] < 3600:
        return hit[1]
    r = c.execute("""select extract(epoch from now() - min(primera_vez)) / 86400 as d from anuncios
                     where nicho = %s and plataforma <> 'propia'""", (k,)).fetchone()
    v = float(r["d"] or 0) if r else 0.0
    _seguimiento_cache[k] = (time.monotonic(), v)
    return v


def cargar_ajustes(c=None) -> dict:
    def leer(cx):
        return {r["clave"]: r["valor"] for r in cx.execute("select clave, valor from ajustes").fetchall()}
    filas = leer(c) if c is not None else _con(leer)
    aj = dict(DEFECTOS)
    aj.update({k: v for k, v in filas.items() if k in DEFECTOS})
    aj["margenes"] = filas.get("margenes") or {}
    return aj


def margen_para(c, ficha_id: int | None, nicho: str | None, grado: str | None, extras: dict | None, aj: dict) -> dict:
    """margenes.margen_de con los ajustes ya cargados (sin otra lectura de `ajustes`)."""
    globales = {k: aj.get(k) for k in M.GLOBALES}
    if ficha_id:
        return M.margen_de(int(ficha_id), grado, extras, _c=c, _ajustes=(aj.get("margenes") or {}, globales))
    return M.resolver(aj.get("margenes") or {}, globales, nicho, None)


def _con(f):
    with conn() as c:
        return f(c)


# ───────────── precio de mercado ─────────────
class _Cache:
    """Cache de estimar() durante una pasada (misma ficha+grado+extras → mismo resultado).
    Con `excluir` (el propio anuncio evaluado y, desde el 12/11, los del mismo vendedor y sus copias con otra
    cuenta): si alguno está entre los comparables, se pide a mercado el precio SIN ellos (no se cachea, es de ese
    anuncio); si no, vale el de la cache."""
    def __init__(self):
        self.d = {}

    def estimar(self, ficha_id, grado, extras, excluir=None):
        clave = (ficha_id, grado, json.dumps(extras or {}, sort_keys=True))
        if clave not in self.d:
            self.d[clave] = _estimar(ficha_id, grado, extras)
        r = self.d[clave]
        excluir = [excluir] if isinstance(excluir, str) else list(excluir or [])
        comparables = set(r.get("comparables") or []) if r else set()
        fuera = [x for x in excluir if x in comparables]
        if fuera:
            return _estimar(ficha_id, grado, extras, excluir=fuera)
        return r


def _estimar(ficha_id, grado, extras, excluir: list | None = None):
    from ..mercado import estimar   # lo escribe el agente de mercado
    try:
        r = estimar(ficha_id, grado, extras or {}, excluir=list(excluir)) if excluir else \
            estimar(ficha_id, grado, extras or {})
    except Exception as e:           # sin datos o fallo puntual: no es candidata, no tumba la pasada
        log.warning("estimar(%s,%s) falló: %s", ficha_id, grado, e)
        return None
    if not r or r.get("precio") is None:
        return None
    # tiempo en venderse: parámetros del análisis de supervivencia de esa ficha+grado (mercado.tiempos).
    # Sin ellos, calculo.tiempo_de usa la curva antigua (provisional).
    try:
        from ..mercado import tiempos
        t = tiempos.modelo_de(ficha_id, grado)
        if t:
            r["tiempos"] = t
    except Exception as e:  # noqa: BLE001
        log.warning("tiempos(%s,%s) falló: %s", ficha_id, grado, e)
    return r


def _confianza(ref: dict) -> str:
    if ref.get("fuente") == "manual":
        return ref.get("confianza") or "alta"      # precio puesto por Pau (correcciones): manda
    conf = ref.get("confianza") or "baja"
    if (ref.get("n_comparables") or 0) < MIN_COMPARABLES:
        conf = "baja"
    return conf


def precio_venta_conservador(ref: dict, conf: str) -> tuple[float, str]:
    """Precio de venta para decidir (regla de Pau: entre p40 y mediana, nunca la mediana sin más).
      confianza alta        → punto medio entre p40 y mediana
      confianza media/baja  → p40 (pocas ventas o precio sacado de lo que se pide: lo prudente)
    Sin p40 (estimaciones antiguas) → la mediana. Nunca por encima de la mediana."""
    med = float(ref["precio"])
    # Sin ventas reales detrás (precio sacado de lo que se pide), los extras (caja, accesorios…) no pueden
    # subir el precio de venta por encima de la mediana del producto sin ellos: «nunca ha de fallar» (12/11).
    if (ref.get("fuente") or "") not in ("ventas", "ventas_ajustadas"):
        subida = sum(float(v) for k, v in (ref.get("ajustes_aplicados") or {}).items()
                     if k.startswith("extra:") and isinstance(v, (int, float)) and v > 0)
        med = med - subida
    p40 = ref.get("p40")
    if p40 is None:
        return med, "mediana"
    p40 = min(float(p40), med)
    if (ref.get("fuente") or "") in ("ventas", "ventas_ajustadas") and conf in ("alta", "media"):
        return round(med, 2), "mediana_ventas"      # 13/11 (Pau): con ventas reales detrás, lo que se vende
    if conf == "alta":
        return round((p40 + med) / 2, 2), "media_p40_mediana"
    return round(p40, 2), "p40"


def _extras_tras_arreglo(arreglo: dict, extras: dict) -> dict:
    e = dict(extras or {})
    if arreglo["id"] == "cargador_cable":
        e["cargador"] = True
    return e


# ───────────── vías ─────────────
def calcular_vias(*, compra: float, ficha_id: int, grado: str, extras: dict, nicho: str | None,
                  aj: dict, mano: bool, arreglos: list[dict], cache: _Cache | None = None,
                  margen: dict | None = None, excluir=None, desplazamiento_km: float | None = None,
                  zona: str | None = None) -> dict | None:
    """{"A":.., "B":.. (o ausente), "elegida": 'A'|'B'|None, "precio_ref":.., "confianza":.., "margen":..}.
    elegida=None si ninguna vía pasa los mínimos del margen de su nicho/subnicho. None si no hay precio.
    `excluir` = id (o ids) que no cuentan como comparables: el anuncio evaluado, los de su vendedor y sus copias.
    `desplazamiento_km` / `zona`: ver calculo.desglose_via (sin envío y lejos; islas).
    El precio de venta de cada vía es el conservador (entre p40 y mediana, ver precio_venta_conservador)."""
    cache = cache or _Cache()
    if margen is None:
        with conn() as c:
            margen = margen_para(c, ficha_id, nicho, grado, extras, aj)
    ref = cache.estimar(ficha_id, grado, extras, excluir)
    if not ref:
        return None
    conf = _confianza(ref)
    venta_a, regla_a = precio_venta_conservador(ref, conf)
    out = {"precio_ref": ref, "confianza": conf, "margen": margen}
    lugar = {"desplazamiento_km": desplazamiento_km, "zona": zona}
    out["A"] = K.desglose_via(precio_venta=venta_a, compra=compra, nicho=nicho, aj=aj, mano=mano, ref=ref, **lugar)
    out["A"]["regla_precio_venta"] = regla_a

    mejor_b = None
    for arr in arreglos:
        g_hasta = arr.get("grado_hasta") or grado
        ref_b = cache.estimar(ficha_id, g_hasta, _extras_tras_arreglo(arr, extras), excluir)
        if not ref_b:
            continue
        conf_b = _confianza(ref_b)
        venta_b, regla_b = precio_venta_conservador(ref_b, conf_b)
        d = K.desglose_via(precio_venta=venta_b, compra=compra, nicho=nicho, aj=aj, mano=mano,
                           ref=ref_b, arreglo=arr, valor_recuperable=venta_a, **lugar)
        d["confianza"] = conf_b
        d["regla_precio_venta"] = regla_b
        # se prefieren los que sabes hacer; entre iguales, el de más beneficio
        clave = (d["se_hacer"], d["beneficio"])
        if mejor_b is None or clave > (mejor_b["se_hacer"], mejor_b["beneficio"]):
            mejor_b = d
    if mejor_b:
        out["B"] = mejor_b

    def pasa(via):
        d = out.get(via)
        if not d or (via == "B" and d.get("confianza") == "baja"):
            return False
        if via == "A" and margen["solo_con_arreglo"]:
            return False                      # mandos: solo merecen la pena si hay arreglo
        return d["beneficio"] >= minimo_de(margen, via) and d["rentabilidad"] >= margen["rent_min"]
    viables = [v for v in ("A", "B") if pasa(v)]
    out["elegida"] = max(viables, key=lambda v: out[v]["beneficio"]) if viables else None
    if out["elegida"] is None and out.get("B") and out["B"]["beneficio"] > out["A"]["beneficio"]:
        out["mejor_no_viable"] = "B"
    return out


def minimo_de(margen: dict, via: str) -> float:
    return margen["neto_min"] if via == "A" else margen["neto_min_arreglo"]


def arreglos_aplicables(c, anuncio: dict, aj: dict) -> list[dict]:
    """Arreglos activos del nicho que encajan con el anuncio (los que marcó normalizar en
    `arreglable` o los que detecta su texto), baratos y cortos, y que mejoran el grado."""
    filas = c.execute("""select * from arreglos where activo and %s = any(nichos)
                         and coste_pieza <= %s and minutos <= %s""",
                      (anuncio.get("nicho") or "", aj["arreglo_max_coste"], aj["arreglo_max_min"])).fetchall()
    marcados = {str(x) for x in (anuncio.get("arreglable") or [])}
    texto = K.sin_tildes(f"{anuncio.get('titulo') or ''} {anuncio.get('descripcion') or ''}")
    res = []
    for a in filas:
        detecta = [K.sin_tildes(p) for p in (a["detecta"] or [])]
        if a["id"] in marcados or any(p and p in texto for p in detecta):
            if K.grado_mejora(anuncio.get("grado"), a):
                res.append(a)
    return res


# ───────────── puntuar ─────────────
def _descartar(c, anuncio_id: str, motivo: str, detalle: dict | None = None) -> None:
    c.execute("""insert into oportunidades_descartes (anuncio_id, evaluada_en, motivo, detalle)
                 values (%s, now(), %s, %s::jsonb)
                 on conflict (anuncio_id) do update set evaluada_en=now(), motivo=excluded.motivo,
                                                        detalle=excluded.detalle""",
              (anuncio_id, motivo, json.dumps(detalle or {}, default=str)))
    # si había oportunidad «viva» y ya no lo es → caducada (las que Pau ya tocó no se tocan)
    c.execute("""update oportunidades set estado='caducada', calculada_en=now()
                 where anuncio_id=%s and estado = any(%s)""", (anuncio_id, list(ESTADOS_VIVOS)))


def _contexto_vendedor(c, anuncio: dict) -> tuple[int, float | None]:
    """(anuncios activos del mismo vendedor con la misma ficha, días desde su alta si se sabe)."""
    iguales = 0
    if anuncio.get("vendedor_id") and anuncio.get("ficha_id"):
        iguales = c.execute("""select count(*) n from anuncios where vendedor_id=%s and ficha_id=%s
                               and estado in ('activo','reservado')""",
                            (anuncio["vendedor_id"], anuncio["ficha_id"])).fetchone()["n"]
    raw = anuncio.get("raw") or {}
    alta = None
    for ruta in (("user", "register_date"), ("seller", "register_date"), ("user", "registered_at")):
        v = raw
        for k in ruta:
            v = v.get(k) if isinstance(v, dict) else None
        if v:
            alta = v
            break
    dias = None
    if isinstance(alta, (int, float)):
        dias = K.dias_desde(datetime.fromtimestamp(alta / 1000 if alta > 1e11 else alta, timezone.utc))
    return iguales, dias


def texto_clave(titulo: str | None, descripcion: str | None) -> str:
    """Título + descripción en minúsculas, sin tildes ni signos (para comparar anuncios casi iguales)."""
    t = K.sin_tildes(f"{titulo or ''} {descripcion or ''}")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", t)).strip()[:800]


def parecidos(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


SIMILITUD_GEMELO = 0.90      # textos «casi iguales» (las plantillas de Wallapop de dos objetos distintos dan ~0,8–0,9)
HORAS_GEMELO = 48            # ventana para «el mismo texto en varias cuentas a la vez»
PREFIJO_RACIMO = 7           # ids de vendedor de Wallapop casi consecutivos comparten los 7 primeros caracteres
MIN_RACIMO = 2               # otras cuentas con el mismo prefijo vistas esta semana ⇒ alta en tanda


def contexto_anuncio(c, anuncio: dict) -> dict:
    """Lo que hace falta mirar en la base para la sospecha de estafa y para limpiar comparables:
      excluir  = ids que no pueden ser comparables de este anuncio: los del MISMO vendedor (misma ficha) y las
                 copias casi idénticas de otra cuenta en el mismo código postal (dos Steam Deck de Las Palmas que se
                 usaban la una a la otra)
      gemelos  = nº de anuncios de OTRAS cuentas con el texto casi igual publicados a ±48 h (timo en serie)
      racimo   = la cuenta tiene ≥ 2 «hermanas» de id casi consecutivo vistas en 7 días (altas en tanda)"""
    out = {"excluir": [], "gemelos": 0, "racimo": False, "gemelos_ids": []}
    aid, vend, fid = anuncio["id"], anuncio.get("vendedor_id"), anuncio.get("ficha_id")
    if vend and fid:
        out["excluir"] = [r["id"] for r in c.execute(
            "select id from anuncios where vendedor_id=%s and ficha_id=%s and id<>%s", (vend, fid, aid)).fetchall()]
    if fid:
        pub = anuncio.get("publicado_en") or anuncio.get("primera_vez")
        filas = c.execute("""
            select id, titulo, descripcion, cp, publicado_en, primera_vez from anuncios
            where ficha_id=%s and id<>%s and vendedor_id is distinct from %s
              and (cp is not distinct from %s
                   or coalesce(publicado_en, primera_vez) between %s::timestamptz - make_interval(hours => %s)
                                                              and %s::timestamptz + make_interval(hours => %s))
            limit 300""", (fid, aid, vend, anuncio.get("cp"), pub, HORAS_GEMELO, pub, HORAS_GEMELO)).fetchall() \
            if pub else []
        propio = texto_clave(anuncio.get("titulo"), anuncio.get("descripcion"))
        if len(propio) >= 40:
            for f in filas:
                if parecidos(propio, texto_clave(f["titulo"], f["descripcion"])) < SIMILITUD_GEMELO:
                    continue
                cuando = f["publicado_en"] or f["primera_vez"]
                if cuando and abs((cuando - pub).total_seconds()) <= HORAS_GEMELO * 3600:
                    out["gemelos"] += 1
                    out["gemelos_ids"].append(f["id"])
                if anuncio.get("cp") and f["cp"] == anuncio.get("cp"):
                    out["excluir"].append(f["id"])      # mismo objeto con otra cuenta: no es comparable
    if vend and len(vend) >= 10:
        n = c.execute("""select count(distinct vendedor_id) n from anuncios
                         where left(vendedor_id, %s) = left(%s, %s) and vendedor_id <> %s
                           and primera_vez >= now() - interval '7 days'""",
                      (PREFIJO_RACIMO, vend, PREFIJO_RACIMO, vend)).fetchone()["n"]
        out["racimo"] = n >= MIN_RACIMO
    out["excluir"] = list(dict.fromkeys(out["excluir"]))
    return out


def puntuar(anuncio_id: str, *, _cache: _Cache | None = None, _aj: dict | None = None) -> dict | None:
    with conn() as c:
        return _puntuar(c, anuncio_id, _cache or _Cache(), _aj or cargar_ajustes(c))


def _puntuar(c, anuncio_id: str, cache: _Cache, aj: dict) -> dict | None:
    a = c.execute("select * from anuncios where id=%s", (anuncio_id,)).fetchone()
    if not a:
        return None
    if a["estado"] != "activo":
        _descartar(c, anuncio_id, "no_activo", {"estado": a["estado"]})
        return None
    texto = f"{a['titulo'] or ''} {a['descripcion'] or ''}"
    prob = K.problema_excluyente(a["problemas"], texto)
    if prob:
        _descartar(c, anuncio_id, f"problema:{prob}")
        return None
    if not a["ficha_id"] or not a["grado"]:
        _descartar(c, anuncio_id, "sin_ficha")
        return None
    precio = float(a["precio"])
    if precio > float(aj["tope_articulo"]):
        _descartar(c, anuncio_id, "por_encima_del_tope", {"precio": precio, "tope": aj["tope_articulo"]})
        return None
    if precio <= 0:
        _descartar(c, anuncio_id, "precio_cero")
        return None

    zona = aj["zona"]
    dist = K.haversine_km(zona.get("lat"), zona.get("lon"), a["lat"], a["lon"])
    mano = dist is not None and dist <= float(zona.get("radio_km_mano", 30))
    # Lejos y sin envío: no se puede comprar por envío. No se cuenta un envío ficticio: se cuenta ir a buscarlo
    # (desplazamiento por km, ver calculo.coste_desplazamiento) y sale con bandera (auditoría 12/11).
    lejos_sin_envio = not mano and a["envio"] is False
    desplazamiento_km = (dist if dist is not None else 600.0) if lejos_sin_envio else None   # sin ubicación: lejos
    zona_cp = K.zona_de(a["cp"])
    ctx = contexto_anuncio(c, a)
    excluir = [anuncio_id] + ctx["excluir"]

    nicho = a["nicho"]
    arreglos = arreglos_aplicables(c, a, aj)
    margen = margen_para(c, a["ficha_id"], nicho, a["grado"], a["extras"] or {}, aj)
    vias = calcular_vias(compra=precio, ficha_id=a["ficha_id"], grado=a["grado"], extras=a["extras"] or {},
                         nicho=nicho, aj=aj, mano=mano, arreglos=arreglos, cache=cache, margen=margen,
                         excluir=excluir, desplazamiento_km=desplazamiento_km, zona=zona_cp)
    if vias is None:
        _descartar(c, anuncio_id, "sin_precio")
        return None
    if (vias["precio_ref"].get("n_comparables") or 0) < MIN_COMPARABLES and vias["precio_ref"].get("fuente") != "manual":
        # pocos comparables: ni siquiera como orientativa
        _descartar(c, anuncio_id, "confianza_baja", {"n_comparables": vias["precio_ref"].get("n_comparables")})
        return None
    via = vias["elegida"]
    if via is None:
        cual = vias.get("mejor_no_viable") or ("B" if margen["solo_con_arreglo"] and vias.get("B") else "A")
        ref_d = vias[cual]
        if cual == "A" and margen["solo_con_arreglo"]:
            motivo = "solo_con_arreglo"
        elif ref_d["beneficio"] < minimo_de(margen, cual):
            motivo = "beneficio_bajo"
        else:
            motivo = "rentabilidad_baja"
        _descartar(c, anuncio_id, motivo, {"beneficio": ref_d["beneficio"], "rentabilidad": ref_d["rentabilidad"],
                                           "margen": margen["clave"], "desplazamiento": ref_d.get("desplazamiento"),
                                           "aduana": ref_d.get("aduana")})
        return None
    d = vias[via]
    conf = d.get("confianza", vias["confianza"]) if via == "B" else vias["confianza"]

    dias_pub = K.dias_desde(a["publicado_en"])
    iguales, dias_vend = _contexto_vendedor(c, a)
    vendedor = c.execute("select * from vendedores where id=%s", (a["vendedor_id"],)).fetchone() \
        if a.get("vendedor_id") else None
    banderas = K.banderas_de(anuncio=a, precio_mercado=float(vias["precio_ref"]["precio"]), confianza=conf,
                             via=via, se_hacer=d.get("se_hacer"), dias_publicado=dias_pub,
                             iguales_vendedor=iguales, dias_vendedor=dias_vend, contexto=ctx, vendedor=vendedor)
    if lejos_sin_envio and "lejos_sin_envio" not in banderas:
        banderas = [*banderas, "lejos_sin_envio"]
    riesgo = K.riesgo_de(banderas)
    # 13/11: vendedor con buena reputación (≥ 10 valoraciones y nota ≥ 4,5, sin denuncias) suma a la nota
    bono = K.BONO_REPUTACION if K.buena_reputacion(vendedor) else 0.0
    if conf == "baja":
        # comparables hay, pero el precio no es fiable (sale de lo que se PIDE, sin ventas): orientativa.
        # La nota ordena (como si fuera «media») pero con tope bajo: nunca se recomienda comprar.
        nota = min(K.nota_de(d["beneficio"], d["rentabilidad"], d["prob_14d"], riesgo, "media",
                             sospechoso="precio_sospechoso" in banderas) + bono, NOTA_MAX_CONFIANZA_BAJA)
    else:
        nota = min(100.0, K.nota_de(d["beneficio"], d["rentabilidad"], d["prob_14d"], riesgo, conf,
                                    sospechoso="precio_sospechoso" in banderas) + bono)
    # Fase 0: si el precio sale solo de lo que PIDEN (sin ventas reales detectadas), la oportunidad
    # se enseña como orientativa pero nunca llega a nota de aviso ni se recomienda comprar.
    if (vias["precio_ref"].get("fuente") or "pedidos") == "pedidos":
        banderas = list(banderas) + ["sin_ventas_reales"]
        nota = min(nota, 49.0)
    # Sospecha de estafa, modelo dudoso, le falta algo: nunca fiable ni recomendable (auditoría 12/11)
    no_fiable = K.no_fiable(banderas)
    if no_fiable:
        nota = min(nota, K.NOTA_MAX_NO_FIABLE)

    arreglo = next((x for x in arreglos if x["id"] == d.get("arreglo_id")), None)
    ref_via = vias["precio_ref"] if via == "A" else cache.estimar(
        a["ficha_id"], arreglo.get("grado_hasta") or a["grado"], _extras_tras_arreglo(arreglo, a["extras"] or {}),
        anuncio_id)
    minimo = minimo_de(margen, via)

    def calc(x):
        return K.desglose_via(precio_venta=d["precio_venta"], compra=x, nicho=nicho, aj=aj, mano=mano,
                              ref=ref_via, arreglo=arreglo, valor_recuperable=vias["A"]["precio_venta"],
                              desplazamiento_km=desplazamiento_km, zona=zona_cp)
    # máximo: lo que aún deja neto_min y rent_min · objetivo: lo que daría rent_objetivo (a él apunta la apertura)
    maximo = K.maximo_compra(calc, minimo, margen["rent_min"], aj["tope_articulo"])
    objetivo = K.maximo_compra(calc, minimo, margen["rent_objetivo"], aj["tope_articulo"])
    bajadas = float(a["precio_inicial"] or precio) > precio
    desc_viejo = K.descuento_apertura(dias_publicado=dias_pub, bajadas=bajadas, favoritos=a["favoritos"],
                                      conversaciones=a["conversaciones"])
    apertura, descuento = K.apertura_objetivo(pedido=precio, maximo=maximo, objetivo=objetivo,
                                              dias_publicado=dias_pub, descuento_viejo=desc_viejo)

    desglose = {"A": vias["A"], "elegida": via, "precio_ref": vias["precio_ref"],
                "margen": margen, "precio_objetivo": objetivo,
                "distancia_km": dist, "mano": mano, "descuento_apertura": descuento,
                "puntos_riesgo": sum(K.PESO_BANDERA.get(x, 0) for x in banderas),
                "confianza": conf, "recomendar_compra": conf != "baja" and not no_fiable,
                "vendedor": K.vendedor_resumen(vendedor)}
    if bono:
        desglose["bono_reputacion"] = bono
    if ctx["gemelos_ids"] or ctx["racimo"]:
        desglose["estafa"] = {"gemelos": ctx["gemelos_ids"][:10], "cuenta_reciente": ctx["racimo"],
                              "motivos": K.motivos_estafa(
                                  anuncio=a, precio_mercado=float(vias["precio_ref"]["precio"]),
                                  gemelos=ctx["gemelos"], racimo=ctx["racimo"],
                                  envio_fuera="envio_fuera_wallapop" in banderas, solo_envio="solo_envio" in banderas)}
    if ctx["excluir"]:
        desglose["comparables_excluidos"] = ctx["excluir"][:20]     # mismo vendedor / copias con otra cuenta
    if vias.get("B"):
        desglose["B"] = vias["B"]
    previa = c.execute("select estado, desglose from oportunidades where anuncio_id=%s", (anuncio_id,)).fetchone()
    if previa and previa["desglose"].get("acciones"):
        desglose["acciones"] = previa["desglose"]["acciones"]

    # 13/11 (Pau): lo normal en Wallapop es ofertar. El beneficio que se muestra y por el que se ordena es el de
    # comprar a la oferta sugerida (apertura); el de pagar lo que piden queda como «peor caso».
    d_of = calc(apertura) if apertura and float(apertura) < precio else d
    # Tiempo en venderse (13/11): análisis de supervivencia (mercado.tiempos) que corrige el sesgo de censura de
    # los primeros días. Provisional si hay pocos eventos o si solo se puede dar un límite inferior («más de X»).
    # Sin modelo (ficha sin datos de seguimiento) queda el parche antiguo: con < 30 días siguiendo el nicho,
    # mínimo prudente de 7 días.
    tv = d.get("tiempo_venta") or {}
    if tv.get("metodo") != "supervivencia" and _dias_seguimiento(c, nicho) < SEGUIMIENTO_TIEMPOS_FIABLE:
        for x in (d, d_of):
            x["dias_venta"] = max(float(x.get("dias_venta") or 0), DIAS_VENTA_MIN_PROVISIONAL)
    desglose["dias_provisional"] = bool(tv.get("provisional", True))
    desglose["tiempo_venta"] = {**tv, "dias": d["dias_venta"], "prob_14d": d["prob_14d"]}
    desglose["peor_caso"] = {k: d.get(k) for k in ("compra", "coste_total", "beneficio", "rentabilidad")}
    desglose["ofertando"] = {k: d_of.get(k) for k in ("compra", "coste_total", "beneficio", "rentabilidad",
                                                      "envio_compra", "proteccion")}
    fila = {"anuncio_id": anuncio_id, "via": via, "arreglo_id": d.get("arreglo_id"), "precio_compra": precio,
            "precio_venta": d["precio_venta"], "costes": K.costes_de(d_of), "beneficio": d_of["beneficio"],
            "rentabilidad": d_of["rentabilidad"], "dias_venta": d["dias_venta"], "prob_14d": d["prob_14d"],
            "riesgo": riesgo, "banderas": banderas, "nota": nota, "apertura": apertura, "maximo": maximo,
            "desglose": desglose, "distancia_km": dist}
    # caducada que vuelve a estar activa → nueva; lo que Pau ya tocó conserva su estado
    c.execute("""insert into oportunidades (anuncio_id, calculada_en, via, arreglo_id, precio_compra, precio_venta,
                   costes, beneficio, rentabilidad, dias_venta, prob_14d, riesgo, banderas, nota, apertura, maximo,
                   desglose, distancia_km)
                 values (%(anuncio_id)s, now(), %(via)s, %(arreglo_id)s, %(precio_compra)s, %(precio_venta)s,
                   %(costes)s, %(beneficio)s, %(rentabilidad)s, %(dias_venta)s, %(prob_14d)s, %(riesgo)s,
                   %(banderas)s::jsonb, %(nota)s, %(apertura)s, %(maximo)s, %(desglose)s::jsonb, %(distancia_km)s)
                 on conflict (anuncio_id) do update set calculada_en=now(), via=excluded.via,
                   arreglo_id=excluded.arreglo_id, precio_compra=excluded.precio_compra,
                   precio_venta=excluded.precio_venta, costes=excluded.costes, beneficio=excluded.beneficio,
                   rentabilidad=excluded.rentabilidad, dias_venta=excluded.dias_venta, prob_14d=excluded.prob_14d,
                   riesgo=excluded.riesgo, banderas=excluded.banderas, nota=excluded.nota,
                   apertura=case when oportunidades.estado='negociando' then oportunidades.apertura
                                 else excluded.apertura end,
                   maximo=excluded.maximo, desglose=excluded.desglose, distancia_km=excluded.distancia_km,
                   estado=case when oportunidades.estado='caducada' then 'nueva' else oportunidades.estado end""",
              {**fila, "banderas": json.dumps(banderas), "desglose": json.dumps(desglose, default=str)})
    c.execute("delete from oportunidades_descartes where anuncio_id=%s", (anuncio_id,))
    # 14/11 (Pau: «que abran bien siempre»): un anuncio que pasa a ser chollo conservaba su próxima revisión
    # (hasta 12 h vista) ⇒ salía en la lista ya vendido. Como mucho 15 min desde ahora.
    c.execute("""update anuncios set proxima_revision = least(coalesce(proxima_revision, now()), now() + interval '15 minutes')
                 where id = %s""", (anuncio_id,))
    fila["estado"] = previa["estado"] if previa and previa["estado"] != "caducada" else "nueva"
    return fila


SQL_PENDIENTES = """
select a.id from anuncios a
left join oportunidades o on o.anuncio_id = a.id
left join oportunidades_descartes x on x.anuncio_id = a.id
where a.estado = 'activo' and a.normalizado_en is not null
  and (o.estado is null or o.estado in ('nueva','vista','caducada'))
  and (
        (o.anuncio_id is null and x.anuncio_id is null)
     or greatest(a.normalizado_en, coalesce(a.modificado_en, a.normalizado_en),
                 coalesce((select max(h.en) from historial h where h.anuncio_id = a.id), a.normalizado_en),
                 coalesce((select max(p.calculado_en) from precios p where p.ficha_id = a.ficha_id), a.normalizado_en),
                 coalesce((select v.actualizado_en from vendedores v where v.id = a.vendedor_id), a.normalizado_en))
        > coalesce(o.calculada_en, x.evaluada_en)
  )
order by a.primera_vez desc
limit %s
"""


def caducar() -> int:
    """Oportunidades vivas cuyo anuncio ya no está activo → 'caducada'."""
    with conn() as c:
        r = c.execute("""update oportunidades o set estado='caducada', calculada_en=now()
                         from anuncios a where a.id=o.anuncio_id and a.estado <> 'activo'
                         and o.estado = any(%s)""", (list(ESTADOS_VIVOS),))
        return r.rowcount


def puntuar_pendientes(limite: int = 2000) -> int:
    """Puntúa los anuncios pendientes. Devuelve cuántas oportunidades quedaron escritas/actualizadas."""
    caducadas = caducar()
    with conn() as c:
        ids = [r["id"] for r in c.execute(SQL_PENDIENTES, (limite,)).fetchall()]
        aj = cargar_ajustes(c)
    cache, n = _Cache(), 0
    for aid in ids:
        try:
            with conn() as c:
                if _puntuar(c, aid, cache, aj):
                    n += 1
        except Exception:
            log.exception("puntuar %s", aid)
    if ids or caducadas:
        log.info("oportunidades: %d evaluados, %d candidatas, %d caducadas", len(ids), n, caducadas)
    return n


# ───────────── simular ─────────────
def simular(precio_compra: float, ficha_id: int, grado: str, extras: dict | None = None,
            arreglo_id: str | None = None, nicho: str | None = None) -> dict:
    """Desglose para un precio de compra hipotético. Sin anuncio no se sabe la distancia:
    se cuenta envío de compra. Con `arreglo_id` añade la vía B con ese arreglo."""
    with conn() as c:
        aj = cargar_ajustes(c)
        if nicho is None:
            f = c.execute("select nicho from fichas where id=%s", (ficha_id,)).fetchone()
            nicho = f["nicho"] if f else None
        margen = margen_para(c, ficha_id, nicho, grado, extras or {}, aj)
        arreglos = []
        if arreglo_id:
            arr = c.execute("select * from arreglos where id=%s", (arreglo_id,)).fetchone()
            if arr:
                arreglos = [arr]
    vias = calcular_vias(compra=float(precio_compra), ficha_id=ficha_id, grado=grado, extras=extras or {},
                         nicho=nicho, aj=aj, mano=False, arreglos=arreglos, margen=margen)
    if vias is None:
        return {"error": "sin precio de mercado para esa ficha y grado", "elegida": None}
    out = {k: vias[k] for k in ("A", "B", "elegida", "precio_ref", "confianza", "margen") if k in vias}
    if vias["confianza"] == "baja":
        out["elegida"] = None
        out["aviso"] = "confianza baja (< 5 comparables): no se recomienda comprar"
    return out


def main(args=None) -> None:
    """Pasada manual: python -c 'from segundea.oportunidades import main; main()'."""
    from .. import salud
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            n = puntuar_pendientes()
            salud.latido("oportunidades", candidatas=n)
        except Exception as e:
            salud.fallo("oportunidades", e)
        if args and "--una" in args:
            return
        time.sleep(60)
