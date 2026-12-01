"""Laboratorio de precios: ¿cuánto acierta la valoración y qué parámetros la mejoran?

Validación «sin mirar el futuro» (rolling origin): se parte el periodo con ventas en instantes T₀ < T₁ < … (cada
`--paso` minutos). En cada Tₖ se reconstruye el mercado TAL COMO ESTABA (anuncios vistos antes de Tₖ y aún no
terminados, con el precio que tenían en Tₖ según `historial`; ventas con fecha < Tₖ) y se valoran las ventas que
ocurren en (Tₖ, Tₖ₊₁]. Sus anuncios (y los de su vendedor en esa ficha) se quitan de la muestra de Tₖ: el propio
anuncio no puede ser su comparable (como `estimar(excluir=…)`). Es un leave-one-out por bloques temporales.

Precio de decisión = el de oportunidades (`precio_venta_conservador`: p40, o media p40–mediana con confianza alta).
Error = decisión / precio real − 1.  Métrica principal: % sobrevaloradas (> +10 %): compra con pérdidas.
Secundarias: error absoluto mediano, % dentro de ±10 %, % infravaloradas (< −10 %: chollos perdidos), cobertura.

Solo LEE la base (SELECT). El cálculo usa `precios.recalcular(datos=…, escribir=False)` en memoria.

Resultados 13/11 (541 ventas de ~24 h, 380 fiables con precio; IC90 bootstrap por ficha):
  ADOPTADO  mediana prudente con fuente de ventas (`z_mediana_ventas` 0,25) + atípicos z 2,5:
            sobrevaloradas 17,4 → 16,1 % (Δ IC90 [−2,1; −0,5]), dentro ±10 % 29,2 → 31,1 % (Δ [+0,6; +3,0]);
            1.ª mitad 11,4 → 10,8 % · 2.ª mitad 23,1 → 21,0 %; decidibles (confianza media/alta) 13,7 → 11,2 %.
            Cortes únicos (entrena hasta fin−h): 3/6/9 h sobre −3,9/−1,5/−1,4 puntos, dentro nunca pierde > 0,7.
            z 0,5 bajaba más (15,0 %) pero perdía 3–6 puntos de «dentro» en los cortes de 6 y 9 h: descartado.
  DESCARTADO (no robusto en las dos mitades, o pierde > 1 punto de «dentro»):
            cuantil adaptativo a la dispersión (sobre el p40: 0 a −0,6 puntos, pierde «dentro» en la 1.ª mitad);
            prudencia_subir_grado 0 (−1,6 sobre pero −1,3 dentro); min_ventas_solo 8 (−1,9 / −1,0 y peor |err|);
            descuento_pedido / factor por fuente (baja sobre a costa de 3–10 puntos de «dentro»);
            calibración en línea por nicho×fuente (el sesgo es negativo: solo_bajar nunca actúa);
            peso_pedido 0,35, pesos rapido 0,4/0,8, desaparecido 0 (±0,5 puntos: ruido, 2 ventas);
            descuento por tramo de precio (mandos < 100 €: 13 ventas, sobreajuste); antigüedad del pedido
            (pedido_viejo_dias 7 = 21: con 5 días de datos no hay diferencia); min_comparables_directos 3/8 (peor).

Uso:
  DATABASE_URL=… PYTHONPATH=. python scripts/laboratorio_precios.py                 # baseline + informes
  … laboratorio_precios.py --busqueda 400 --ideas                                      # + búsqueda de parámetros
  … laboratorio_precios.py --salida datos/laboratorio                       # guarda JSON + histórico
Cada noche: con --salida se añade una línea a <salida>/historico.jsonl (métricas del baseline) y se deja el
informe completo en <salida>/laboratorio_AAAAMMDD_HHMM.json.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from segundea.db import conn  # noqa: E402
from segundea.mercado import config  # noqa: E402
from segundea.mercado import precios as P  # noqa: E402
from segundea.mercado.coherencia import grupo_capacidad, pares_orden  # noqa: E402
from segundea.mercado.estadistica import cuantil  # noqa: E402
from segundea.mercado.estimar import desde_fila  # noqa: E402

SEGURAS = ("vendido", "reservado_desaparecido", "propia")
# Verdad para optimizar: ventas creíbles. «desaparecido»/«viejo» salen por encima de lo que se vende en la misma ficha
# (ver motivos_vs_vendido): muchas son retiradas, no ventas; se informan aparte pero no guían la búsqueda.
FIABLES = SEGURAS + ("rapido", "bajada_desaparecido")
UMBRAL = 0.10
MIN_COMPARABLES = 3          # oportunidades/puntuar.py

# ───────────── carga (una vez) ─────────────


def cargar() -> dict:
    with conn() as c:
        fichas = {r["id"]: r for r in c.execute(
            "select id, nicho, nombre, clave, marca, modelo, variante from fichas")}
        ventas = c.execute("""
            select v.anuncio_id id, v.ficha_id, v.grado, v.precio, v.peso, v.motivo, v.dias, v.fecha, v.propia,
                   a.extras, a.vendedor_id, a.foto_hash, a.titulo, a.condicion, a.descripcion, a.nicho
            from ventas v join anuncios a on a.id = v.anuncio_id
            where v.ficha_id is not null order by v.fecha""").fetchall()
        anuncios = c.execute("""
            select id, ficha_id, grado, precio, precio_inicial, extras, vendedor_id, foto_hash, titulo, publicado_en,
                   estado, republicado_de, condicion, descripcion, primera_vez, fin_en, nicho
            from anuncios where ficha_id is not null and plataforma <> 'propia' and estado <> 'descartado'
              and problemas = '[]'::jsonb""").fetchall()
        cambios = defaultdict(list)
        for e in c.execute("""select anuncio_id, en, despues from historial where tipo = 'precio'
                              order by anuncio_id, en, id"""):
            try:
                cambios[e["anuncio_id"]].append((e["en"], float((e["despues"] or {}).get("precio"))))
            except (TypeError, ValueError):
                pass
        externos = c.execute("""select id, fuente, ficha_id, grado, precio, vendido, fecha, visto_en from externos
                                where ficha_id is not null""").fetchall()
        p = config.parametros()
        tiendas = {(r["vendedor_id"], r["ficha_id"]) for r in c.execute("""
            select vendedor_id, ficha_id from anuncios
            where vendedor_id is not null and ficha_id is not null and plataforma <> 'propia'
            group by 1, 2 having count(*) >= %s""", (p["tienda_misma_ficha"],))}
    for a in anuncios:
        a["precio"] = float(a["precio"])
        a["precio_inicial"] = float(a["precio_inicial"] or a["precio"])
        a["cambios"] = cambios.get(a["id"], [])
    # componentes de coherencia: fichas que se influyen entre sí (pares de orden + hermanas de capacidad)
    vecinos = defaultdict(set)
    for a_, b_, _ in pares_orden(fichas):
        vecinos[a_].add(b_)
        vecinos[b_].add(a_)
    grupos = defaultdict(list)
    for fid, f in fichas.items():
        g = grupo_capacidad(f)
        if g is not None:
            grupos[g].append(fid)
    for miembros in grupos.values():
        for x in miembros:
            vecinos[x].update(miembros)
    return {"fichas": fichas, "ventas": ventas, "anuncios": anuncios, "externos": externos, "tiendas": tiendas,
            "vecinos": vecinos, "p_base": p, "pesos_base": config.pesos()}


def _precio_en(a: dict, T: datetime) -> float:
    """Precio que tenía el anuncio en T (precio inicial + cambios de `historial` hasta T)."""
    if not a["cambios"]:
        return a["precio"]
    pr = a["precio_inicial"]
    for en, x in a["cambios"]:
        if en > T:
            break
        pr = x
    return pr


def _cierre(D: dict, fids: set) -> set:
    """Fichas necesarias para que la coherencia de `fids` salga igual que calculando todas."""
    res, pila = set(), list(fids)
    while pila:
        f = pila.pop()
        if f in res:
            continue
        res.add(f)
        pila.extend(D["vecinos"].get(f, ()))
    return res


# ───────────── cortes temporales ─────────────


def cortes(D: dict, paso_min: int, inicio: datetime | None = None) -> list[tuple[datetime, datetime]]:
    fechas = [v["fecha"] for v in D["ventas"] if v["fecha"]]
    if not fechas:
        return []
    t0 = inicio or (min(fechas) - timedelta(seconds=1))
    fin = max(fechas)
    res, t = [], t0
    while t < fin:
        res.append((t, t + timedelta(minutes=paso_min)))
        t += timedelta(minutes=paso_min)
    return res


def preparar_corte(D: dict, T: datetime, T2: datetime, cfg: dict) -> tuple[dict, list]:
    """Datos del mercado en T (sin las ventas a evaluar) y las ventas de (T, T2]."""
    pesos = {**D["pesos_base"], **cfg.get("pesos", {})}
    p = {**D["p_base"], **cfg.get("parametros", {})}
    evalua = [v for v in D["ventas"] if T < v["fecha"] <= T2 and not v["propia"]]
    fuera = {v["id"] for v in evalua}
    fuera_vend = {(v["vendedor_id"], v["ficha_id"]) for v in evalua if v["vendedor_id"]}
    desde = T - timedelta(days=p["ventana_dias"])
    ventas = []
    for v in D["ventas"]:
        if not (desde <= v["fecha"] < T):
            continue
        w = 1.0 if v["propia"] else pesos.get(v["motivo"], 0.0)
        if w <= 0:
            continue
        ventas.append({**v, "peso": w})
    activos = []
    for a in D["anuncios"]:
        if a["primera_vez"] > T or (a["fin_en"] is not None and a["fin_en"] <= T):
            continue
        if a["id"] in fuera or (a["vendedor_id"], a["ficha_id"]) in fuera_vend:
            continue
        pr = _precio_en(a, T)
        if pr < 1:
            continue
        activos.append({**a, "precio": pr})
    activos = P.filtrar_tiendas(activos, D["tiendas"], p)
    externos = [e for e in D["externos"]
                if (e["fuente"] == "backmarket" and T - timedelta(days=14) <= e["visto_en"] <= T)
                or (e["fuente"] == "ebay_vendido" and (e["fecha"] or e["visto_en"]) <= T)]
    datos = {"ventas": ventas, "activos": activos, "externos": externos, "seguimiento": {}, "llegadas": {}, "tasa": {},
             "parametros_base": D["p_base"]}
    return datos, evalua


# ───────────── precio de decisión (como oportunidades) ─────────────


def decision(fila: dict | None, nicho: str, grado: str, extras: dict, cfg: dict) -> dict | None:
    if fila is None or fila.get("mediana") is None:
        return None
    f = dict(fila)
    f["nicho"] = nicho
    aj = f["ajustes"]
    q = cfg.get("cuantil_decision", 0.40)
    muestra = aj.get("muestra") or []
    if q != 0.40 and muestra:
        pares = [(float(m[1]), float(m[2])) for m in muestra]
        x = cuantil(pares, q) * float(aj.get("escala") or 1.0)
        for t in (aj.get("techo_ventas"), aj.get("techo_backmarket")):
            if t:
                x = min(x, float(t))
        f["p40"] = min(x, f["mediana"])
    # idea: percentil adaptativo a la dispersión (más dispersión ⇒ cuantil más bajo)
    if cfg.get("cuantil_adaptativo") and muestra and f.get("p25") and f.get("p75") and f["mediana"]:
        disp = (f["p75"] - f["p25"]) / f["mediana"]
        qa = max(0.2, min(0.5, cfg["cuantil_adaptativo"]["base"] - cfg["cuantil_adaptativo"]["k"] * disp))
        pares = [(float(m[1]), float(m[2])) for m in muestra]
        x = cuantil(pares, qa) * float(aj.get("escala") or 1.0)
        for t in (aj.get("techo_ventas"), aj.get("techo_backmarket")):
            if t:
                x = min(x, float(t))
        f["p40"] = min(x, f["mediana"])
    ref = desde_fila(f, grado, extras)
    if ref.get("precio") is None:
        return None
    conf = ref.get("confianza") or "baja"
    n = ref.get("n_comparables") or 0
    if n < MIN_COMPARABLES or aj.get("pocos_datos") or n < 5:
        conf = "baja"
    from segundea.oportunidades.puntuar import precio_venta_conservador
    if cfg.get("sin_media_alta") and conf == "alta":
        precio, regla = precio_venta_conservador(ref, "media")
    else:
        precio, regla = precio_venta_conservador(ref, conf)
    # descuento extra por fuente (idea: menos fe en lo pedido)
    fuente = ref.get("fuente") or "?"
    precio *= cfg.get("factor_fuente", {}).get(fuente, 1.0)
    return {"precio": precio, "mediana": float(ref["precio"]), "conf": conf, "fuente": fuente, "n": n, "regla": regla}


# ───────────── evaluación de una configuración ─────────────


def evaluar(D: dict, cfg: dict, cortes_: list, solo_fichas_eval: bool = True) -> list[dict]:
    """Devuelve una fila por venta evaluada: {id, ficha, nicho, motivo, real, pred, err, conf, fuente, n, T}."""
    # parámetros de módulo que no están en el diccionario `p` (se restauran al acabar)
    viejo_grado = dict(config.FACTOR_GRADO_DEFECTO)
    viejo_extras = config.EXTRAS_PRUDENCIA_PEDIDOS
    if cfg.get("factor_grado"):
        config.FACTOR_GRADO_DEFECTO.update(cfg["factor_grado"])
    if "prudencia_extras" in cfg:
        config.EXTRAS_PRUDENCIA_PEDIDOS = cfg["prudencia_extras"]
    filas_out = []
    try:
        for T, T2 in cortes_:
            datos, evalua = preparar_corte(D, T, T2, cfg)
            if not evalua:
                continue
            fids = _cierre(D, {v["ficha_id"] for v in evalua}) if solo_fichas_eval else set(D["fichas"])
            datos["fichas"] = D["fichas"]
            datos["solo_fichas"] = fids
            filas = P.recalcular(ahora=T, parametros=cfg.get("parametros"), datos=datos, escribir=False)
            for v in evalua:
                g = (v["grado"] or "B").upper()
                nicho = D["fichas"][v["ficha_id"]]["nicho"]
                d = decision(filas.get((v["ficha_id"], g)), nicho, g, v["extras"] or {}, cfg)
                real = float(v["precio"])
                fila = {"id": v["id"], "ficha": v["ficha_id"], "nicho": nicho, "motivo": v["motivo"],
                        "real": real, "T": T.isoformat(), "grado": g, "tipo": tipo_anuncio(v, nicho)}
                if d:
                    fila.update(pred=d["precio"], med=d["mediana"], err=d["precio"] / real - 1,
                                err_med=d["mediana"] / real - 1, conf=d["conf"], fuente=d["fuente"], n=d["n"])
                filas_out.append(fila)
    finally:
        config.FACTOR_GRADO_DEFECTO.clear()
        config.FACTOR_GRADO_DEFECTO.update(viejo_grado)
        config.EXTRAS_PRUDENCIA_PEDIDOS = viejo_extras
    # idea: calibración en línea (solo con lo ya vendido antes de T): multiplicador por nicho×fuente
    if cfg.get("calibracion"):
        filas_out = calibrar_en_linea(filas_out, cfg["calibracion"])
    return filas_out


def tipo_anuncio(v: dict, nicho: str) -> str:
    """Lo que `limpiar_muestra` apartaría de la muestra: excluido (baneada/precintada/edición), nuevo, tienda, pack."""
    if P.es_excluido(v):
        return "excluido"
    if P.es_nuevo(v):
        return "nuevo"
    if P.es_profesional(v):
        return "tienda"
    if P.es_pack(v, nicho):
        return "pack"
    return "normal"


def calibrar_en_linea(filas: list[dict], c: dict) -> list[dict]:
    """Para cada venta, mira las ventas ya ocurridas antes de su corte en el mismo nicho y fuente: si el precio de
    decisión les salió por encima (mediana de real/pred < 1), baja el de ésta en esa proporción (encogido hacia 1
    con k = n/(n+`prior`); solo baja si `solo_bajar`)."""
    por_t = sorted({f["T"] for f in filas})
    hist: dict = defaultdict(list)
    res = []
    for t in por_t:
        lote = [f for f in filas if f["T"] == t]
        for f in lote:
            f = dict(f)
            if "pred" in f:
                h = hist.get((f["nicho"], f["fuente"]), [])
                if len(h) >= c.get("min", 5):
                    r = statistics.median(h)
                    k = len(h) / (len(h) + c.get("prior", 20))
                    m = 1 + k * (r - 1)
                    if c.get("solo_bajar", True):
                        m = min(1.0, m)
                    f["pred"] *= m
                    f["err"] = f["pred"] / f["real"] - 1
            res.append(f)
        for f in lote:        # se aprende después de valorar el lote (sin mirar el futuro)
            if "pred" in f and (not c.get("solo_seguras") or f["motivo"] in SEGURAS):
                hist[(f["nicho"], f["fuente"])].append(f["real"] / f["pred"])
    return res


# ───────────── métricas ─────────────


def metricas(filas: list[dict], solo=None) -> dict:
    fs = [f for f in filas if (solo is None or solo(f))]
    con = [f for f in fs if "err" in f]
    if not con:
        return {"n": len(fs), "cubiertas": 0}
    e = [f["err"] for f in con]
    n = len(e)
    return {"n": len(fs), "cubiertas": n,
            "sobre": sum(x > UMBRAL for x in e) / n, "dentro": sum(abs(x) <= UMBRAL for x in e) / n,
            "bajo": sum(x < -UMBRAL for x in e) / n, "abs_med": statistics.median(abs(x) for x in e),
            "sesgo_med": statistics.median(e), "sobre_20": sum(x > 0.2 for x in e) / n}


def bootstrap(filas: list[dict], fn, n_boot: int = 500, semilla: int = 7, solo=None) -> tuple[float, float]:
    """IC 90 % por bootstrap agrupado por ficha (las ventas de una misma ficha no son independientes)."""
    fs = [f for f in filas if "err" in f and (solo is None or solo(f))]
    grupos = defaultdict(list)
    for f in fs:
        grupos[f["ficha"]].append(f)
    claves = list(grupos)
    if not claves:
        return (math.nan, math.nan)
    rnd = random.Random(semilla)
    vals = []
    for _ in range(n_boot):
        muestra = [x for _ in claves for x in grupos[rnd.choice(claves)]]
        vals.append(fn(muestra))
    vals.sort()
    return vals[int(0.05 * n_boot)], vals[int(0.95 * n_boot) - 1]


def bootstrap_diferencia(a: list[dict], b: list[dict], clave="sobre", n_boot=500, semilla=7, solo=None):
    """IC 90 % de métrica(b) − métrica(a) emparejado por ficha."""
    ia = {f["id"]: f for f in a if "err" in f and (solo is None or solo(f))}
    ib = {f["id"]: f for f in b if "err" in f and (solo is None or solo(f))}
    comunes = set(ia) & set(ib)
    grupos = defaultdict(list)
    for i in comunes:
        grupos[ia[i]["ficha"]].append(i)
    claves = list(grupos)
    if not claves:
        return (math.nan, math.nan)
    rnd = random.Random(semilla)
    vals = []
    for _ in range(n_boot):
        ids = [i for _ in claves for i in grupos[rnd.choice(claves)]]
        vals.append(metricas([ib[i] for i in ids])[clave] - metricas([ia[i] for i in ids])[clave])
    vals.sort()
    return vals[int(0.05 * n_boot)], vals[int(0.95 * n_boot) - 1]


def tramo_n(n):
    return "<5" if n < 5 else "5-14" if n < 15 else "15+"


def informes(filas: list[dict]) -> dict:
    out = {}
    for nombre, clave in (("nicho", lambda f: f["nicho"]), ("fuente", lambda f: f.get("fuente", "sin_precio")),
                          ("motivo", lambda f: f["motivo"]), ("grado", lambda f: f["grado"]),
                          ("tipo", lambda f: f["tipo"]), ("confianza", lambda f: f.get("conf", "sin_precio")),
                          ("n_comparables", lambda f: tramo_n(f["n"]) if "n" in f else "sin_precio")):
        g = defaultdict(list)
        for f in filas:
            g[clave(f)].append(f)
        out[nombre] = {k: metricas(v) for k, v in sorted(g.items())}
    return out


def motivos_fiables(D: dict) -> dict:
    """¿Las «rapido»/«desaparecido» son ventas de verdad? Precio relativo a la mediana de las «vendido» de la misma
    ficha y grado (sin mirar el tiempo: es una comparación descriptiva)."""
    seg = defaultdict(list)
    for v in D["ventas"]:
        if v["motivo"] in SEGURAS:
            seg[(v["ficha_id"], v["grado"] or "B")].append(float(v["precio"]))
    rel = defaultdict(list)
    for v in D["ventas"]:
        k = (v["ficha_id"], v["grado"] or "B")
        ref = [x for x in seg.get(k, [])]
        if v["motivo"] in SEGURAS:
            # sin ella misma
            ref = list(ref)
            ref.remove(float(v["precio"]))
        if len(ref) >= 2:
            rel[v["motivo"]].append(float(v["precio"]) / statistics.median(ref) - 1)
    return {m: {"n": len(x), "mediana": round(statistics.median(x), 4),
                "abs_med": round(statistics.median(abs(y) for y in x), 4),
                "dentro_10": round(sum(abs(y) <= 0.1 for y in x) / len(x), 3),
                "por_encima_10": round(sum(y > 0.1 for y in x) / len(x), 3)} for m, x in rel.items() if x}


# ───────────── búsqueda de parámetros ─────────────

ESPACIO = {
    "parametros.descuento_pedido": [0.80, 0.84, 0.88, 0.92],
    "parametros.z_mediana_ventas": [0.0, 0.25, 0.5, 0.75, 1.0],
    "parametros.mitad_barata_cuantil": [0.3, 0.4, 0.5, 0.6],
    "parametros.vida_media_dias": [7, 30],
    "parametros.min_ventas_solo": [2, 3, 5, 8],
    "parametros.min_ventas_techo": [1, 2, 3],
    "parametros.peso_pedido": [0.2, 0.35, 0.6],
    "parametros.atipicos_z": [2.0, 2.5, 3.0, 3.5],
    "parametros.pedido_viejo_dias": [7, 21],
    "parametros.min_comparables_directos": [3, 5, 8],
    "parametros.prudencia_subir_grado": [0.0, 0.5],
    "pesos.rapido": [0.3, 0.6, 0.8],
    "pesos.desaparecido": [0.0, 0.2, 0.45],
    "pesos.bajada_desaparecido": [0.5, 0.7],
    "cuantil_decision": [0.30, 0.35, 0.40, 0.50],
    "sin_media_alta": [False, True],
    "prudencia_extras": [0.0, 0.5],
}


def poner(cfg: dict, clave: str, valor) -> dict:
    cfg = json.loads(json.dumps(cfg))
    partes = clave.split(".")
    d = cfg
    for x in partes[:-1]:
        d = d.setdefault(x, {})
    d[partes[-1]] = valor
    return cfg


def objetivo(m: dict, base: dict, tolerancia: float) -> float:
    """Menos sobrevaloradas; penaliza perder «dentro ±10 %» más allá de la tolerancia y perder cobertura."""
    pen = max(0.0, (base["dentro"] - tolerancia) - m["dentro"]) * 3
    return m["sobre"] + pen + 0.25 * m["bajo"] * 0  # el «bajo» se informa, no se optimiza


_D = None
_CORTES = None


def _trabajo(cfg):
    t = time.time()
    filas = evaluar(_D, cfg, _CORTES)
    return cfg, filas, time.time() - t


def correr_lote(cfgs: list[dict], procesos: int):
    if procesos <= 1:
        return [_trabajo(c) for c in cfgs]
    import multiprocessing as mp
    with mp.get_context("fork").Pool(procesos) as pool:
        return pool.map(_trabajo, cfgs, chunksize=1)


def resumen_corto(m: dict) -> str:
    if not m.get("cubiertas"):
        return f"n={m.get('n')} sin precio"
    return (f"n={m['cubiertas']}/{m['n']} sobre>10%={m['sobre']:.1%} dentro±10%={m['dentro']:.1%} "
            f"bajo<-10%={m['bajo']:.1%} |err|med={m['abs_med']:.1%} sesgo={m['sesgo_med']:+.1%}")


def oportunidades(D: dict, cfg: dict, margen: float = 0.15, minimo: float = 20.0) -> dict:
    """Aproximación al nº de oportunidades que saldrían AHORA con esa configuración: anuncios activos con precio de
    decisión (confianza media/alta) ≥ pedido × (1 + margen) y ≥ pedido + `minimo` €. No es el cálculo completo de
    oportunidades (costes, envío, IVA…), sirve para comparar configuraciones entre sí."""
    T = max(a["primera_vez"] for a in D["anuncios"])
    datos, _ = preparar_corte(D, T, T, cfg)
    datos["fichas"] = D["fichas"]
    filas = P.recalcular(ahora=T, parametros=cfg.get("parametros"), datos=datos, escribir=False)
    n, n_todas = 0, 0
    for a in datos["activos"]:
        g = (a["grado"] or "B").upper()
        d = decision(filas.get((a["ficha_id"], g)), D["fichas"][a["ficha_id"]]["nicho"], g, a["extras"] or {}, cfg)
        if not d:
            continue
        ok = d["precio"] >= a["precio"] * (1 + margen) and d["precio"] - a["precio"] >= minimo
        n_todas += ok
        n += ok and d["conf"] != "baja"
    return {"oportunidades": n, "oportunidades_incl_baja": n_todas}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paso", type=int, default=30, help="minutos entre cortes (por defecto 30)")
    ap.add_argument("--busqueda", type=int, default=0, help="nº de configuraciones aleatorias a probar")
    ap.add_argument("--ideas", action="store_true", help="probar ideas de modelo")
    ap.add_argument("--procesos", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument("--salida", help="carpeta donde guardar el informe JSON y el histórico")
    ap.add_argument("--cfg", help="JSON con una configuración a evaluar además del baseline")
    ap.add_argument("--semilla", type=int, default=1)
    args = ap.parse_args()

    global _D, _CORTES
    t0 = time.time()
    D = cargar()
    _D = D
    _CORTES = cortes(D, args.paso)
    print(f"Cargado: {len(D['ventas'])} ventas, {len(D['anuncios'])} anuncios, {len(_CORTES)} cortes "
          f"({time.time() - t0:.1f} s)", flush=True)
    informe: dict = {"en": datetime.now(timezone.utc).isoformat(), "paso_min": args.paso,
                     "n_ventas": len(D["ventas"]), "cortes": len(_CORTES)}

    base_cfg: dict = {}
    _, base, dur = _trabajo(base_cfg)
    seg = lambda f: f["motivo"] in SEGURAS  # noqa: E731
    dec = lambda f: f.get("conf") in ("media", "alta")  # noqa: E731
    fia = lambda f: f["motivo"] in FIABLES  # noqa: E731
    mb = metricas(base, fia)
    print(f"\nBASELINE ({dur:.1f} s/configuración)")
    print("  FIABLES   ", resumen_corto(mb), "  ← métrica principal")
    print("  todas     ", resumen_corto(metricas(base)))
    print("  seguras   ", resumen_corto(metricas(base, seg)))
    print("  conf≠baja ", resumen_corto(metricas(base, dec)), "  ← lo que de verdad decide (puntuar no compra con «baja»)")
    tmed_b = sorted(f["T"] for f in base)[len(base) // 2]
    print("  1.ª mitad ", resumen_corto(metricas(base, lambda f: fia(f) and f["T"] < tmed_b)))
    print("  2.ª mitad ", resumen_corto(metricas(base, lambda f: fia(f) and f["T"] >= tmed_b)))
    ic = {k: bootstrap(base, lambda m, k=k: metricas(m)[k], solo=fia) for k in ("sobre", "dentro", "bajo", "abs_med")}
    print("  IC90 fiables:", {k: f"[{a:.1%}, {b:.1%}]" for k, (a, b) in ic.items()})
    informe["baseline"] = {"fiables": mb, "todas": metricas(base), "seguras": metricas(base, seg), "decidibles": metricas(base, dec),
                           "ic90": ic, "informes": informes(base), **oportunidades(D, base_cfg)}
    print("  oportunidades (aprox.):", informe["baseline"]["oportunidades"],
          "· con baja:", informe["baseline"]["oportunidades_incl_baja"])
    for nombre, grupos in informe["baseline"]["informes"].items():
        print(f"\n  por {nombre}:")
        for k, m in grupos.items():
            print(f"    {k:<24} {resumen_corto(m)}")
    informe["motivos_vs_vendido"] = motivos_fiables(D)
    print("\n  Motivo vs mediana de las ventas seguras de la misma ficha+grado:")
    for k, m in informe["motivos_vs_vendido"].items():
        print(f"    {k:<24} {m}")

    # separación temporal simple: entrena hasta un corte y evalúa todo lo posterior de una vez
    fin = max(v["fecha"] for v in D["ventas"])
    informe["temporal"] = {}
    for horas in (12, 6):
        corte = fin - timedelta(hours=horas)
        f_t = evaluar(D, base_cfg, [(corte, fin)])
        informe["temporal"][f"{horas}h"] = metricas(f_t, fia)
        print(f"\n  Temporal (entrena hasta fin−{horas} h, evalúa después, fiables):", resumen_corto(metricas(f_t, fia)))

    resultados = []
    if args.cfg:
        cfg = json.loads(args.cfg)
        _, f_c, _ = _trabajo(cfg)
        d = bootstrap_diferencia(base, f_c, "sobre", solo=fia)
        d2 = bootstrap_diferencia(base, f_c, "dentro", solo=fia)
        print("\nCFG fiables:", resumen_corto(metricas(f_c, fia)), oportunidades(D, cfg),
              f"Δsobre IC90 [{d[0]:+.1%}, {d[1]:+.1%}] Δdentro IC90 [{d2[0]:+.1%}, {d2[1]:+.1%}]")
        print("    seguras:", resumen_corto(metricas(f_c, seg)), "\n    todas:", resumen_corto(metricas(f_c)))
        for nombre, grupos in informes([x for x in f_c if fia(x)]).items():
            print(f"    por {nombre}: " + " · ".join(f"{k}: {m.get('sobre', 0):.0%}/{m.get('dentro', 0):.0%}"
                                                     for k, m in grupos.items() if m.get("cubiertas")))
        informe["cfg"] = {"cfg": cfg, "fiables": metricas(f_c, fia), **oportunidades(D, cfg)}

    if args.busqueda:
        rnd = random.Random(args.semilla)
        cfgs = []
        # 1) una a una (sensibilidad)
        for k, vals in ESPACIO.items():
            for v in vals:
                cfgs.append(poner({}, k, v))
        # 2) aleatorias
        for _ in range(args.busqueda):
            c = {}
            for k, vals in ESPACIO.items():
                if rnd.random() < 0.5:
                    c = poner(c, k, rnd.choice(vals))
            cfgs.append(c)
        t = time.time()
        res = correr_lote(cfgs, args.procesos)
        print(f"\nBúsqueda: {len(cfgs)} configuraciones en {time.time() - t:.0f} s")
        # validación temporal: elegir con la 1.ª mitad del periodo, comprobar en la 2.ª
        tmed = sorted(f["T"] for f in base)[len(base) // 2]
        primera = lambda f: f["T"] < tmed and fia(f)  # noqa: E731
        segunda = lambda f: f["T"] >= tmed and fia(f)  # noqa: E731
        mb1, mb2 = metricas(base, primera), metricas(base, segunda)
        for cfg, filas, _ in res:
            m = metricas(filas, fia)
            m1, m2 = metricas(filas, primera), metricas(filas, segunda)
            if not m.get("cubiertas"):
                continue
            resultados.append({"cfg": cfg, "todas": m, "seguras": metricas(filas, seg), "mitad1": m1, "mitad2": m2,
                               "obj": objetivo(m, mb, 0.03), "obj1": objetivo(m1, mb1, 0.03),
                               "filas": filas})
        resultados.sort(key=lambda r: r["obj1"])
        print("\nMejores según la 1.ª mitad (y cómo les va en la 2.ª):")
        print(f"  base: 1.ª {resumen_corto(mb1)}\n        2.ª {resumen_corto(mb2)}")
        for r in resultados[:10]:
            print(f"  {json.dumps(r['cfg'], ensure_ascii=False)}\n      1.ª {resumen_corto(r['mitad1'])}"
                  f"\n      2.ª {resumen_corto(r['mitad2'])}")
        resultados.sort(key=lambda r: r["obj"])
        print("\nMejores con todo el periodo:")
        for r in resultados[:10]:
            d = bootstrap_diferencia(base, r["filas"], "sobre", solo=fia)
            d2 = bootstrap_diferencia(base, r["filas"], "dentro", solo=fia)
            print(f"  {json.dumps(r['cfg'], ensure_ascii=False)}\n      {resumen_corto(r['todas'])}"
                  f"\n      Δsobre IC90 [{d[0]:+.1%}, {d[1]:+.1%}]  Δdentro IC90 [{d2[0]:+.1%}, {d2[1]:+.1%}]"
                  f"  seguras: {resumen_corto(r['seguras'])}")
        informe["busqueda"] = [{k: v for k, v in r.items() if k != "filas"} for r in resultados[:50]]
        # sensibilidad de un parámetro cada vez
        print("\nSensibilidad (un parámetro cada vez):")
        sens = []
        for r in resultados:
            if len(json.dumps(r["cfg"])) and _una_clave(r["cfg"]):
                sens.append((_una_clave(r["cfg"]), r["todas"]))
        for k, m in sorted(sens, key=lambda x: x[0]):
            print(f"  {k:<48} {resumen_corto(m)}")
        informe["sensibilidad"] = [{"cfg": k, **m} for k, m in sens]

    if args.ideas:
        ideas = {
            "calibracion_nicho_fuente": {"calibracion": {"min": 5, "prior": 20, "solo_bajar": True}},
            "calibracion_rapida": {"calibracion": {"min": 3, "prior": 5, "solo_bajar": True}},
            "calibracion_seguras": {"calibracion": {"min": 3, "prior": 10, "solo_bajar": True, "solo_seguras": True}},
            "cuantil_adaptativo": {"cuantil_adaptativo": {"base": 0.45, "k": 0.4}},
            "cuantil_adaptativo_fuerte": {"cuantil_adaptativo": {"base": 0.5, "k": 0.8}},
            "factor_pedidos_0.92": {"factor_fuente": {"pedidos": 0.92, "mixto": 0.95}},
            "factor_pedidos_0.85": {"factor_fuente": {"pedidos": 0.85, "mixto": 0.92}},
            "factor_grado_plano": {"factor_grado": {"A": 1.0, "C": 0.9, "D": 0.7}},
            # referencia: como antes del 13/11 (sin mediana prudente y atípicos a z 3)
            "antes_13_11": {"parametros": {"z_mediana_ventas": 0.0, "atipicos_z": 3.0}},
            "mediana_prudente_z1": {"parametros": {"z_mediana_ventas": 1.0}},
        }
        if args.cfg:
            ideas.update({f"{k}+cfg": {**json.loads(args.cfg), **v} for k, v in list(ideas.items())})
        res = correr_lote(list(ideas.values()), args.procesos)
        informe["ideas"] = {}
        print("\nIdeas de modelo:")
        for (nombre, _), (cfg, filas, _) in zip(ideas.items(), res):
            m = metricas(filas, fia)
            d = bootstrap_diferencia(base, filas, "sobre", solo=fia)
            informe["ideas"][nombre] = {"todas": m, "delta_sobre_ic90": d}
            print(f"  {nombre:<28} {resumen_corto(m)}  Δsobre IC90 [{d[0]:+.1%}, {d[1]:+.1%}]")

    if args.salida:
        os.makedirs(args.salida, exist_ok=True)
        marca = datetime.now().strftime("%Y%m%d_%H%M")
        with open(os.path.join(args.salida, f"laboratorio_{marca}.json"), "w") as fh:
            json.dump(informe, fh, ensure_ascii=False, indent=1, default=str)
        with open(os.path.join(args.salida, "historico.jsonl"), "a") as fh:
            fh.write(json.dumps({"en": informe["en"], "n_ventas": informe["n_ventas"],
                                 **{f"fiables_{k}": v for k, v in informe["baseline"]["fiables"].items()},
                                 **{f"todas_{k}": v for k, v in informe["baseline"]["todas"].items()},
                                 **{f"seguras_{k}": v for k, v in informe["baseline"]["seguras"].items()},
                                 "oportunidades": informe["baseline"]["oportunidades"]}, default=str) + "\n")
        print(f"\nGuardado en {args.salida}")


def _una_clave(cfg: dict) -> str | None:
    planas = []
    for k, v in cfg.items():
        if isinstance(v, dict):
            planas += [f"{k}.{k2}={v2}" for k2, v2 in v.items()]
        else:
            planas.append(f"{k}={v}")
    return planas[0] if len(planas) == 1 else None


if __name__ == "__main__":
    main()
