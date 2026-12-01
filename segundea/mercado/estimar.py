"""estimar(ficha_id, grado, extras): precio de referencia para un producto concreto.

Lee la fila de `precios` más reciente de esa ficha y grado (si no hay de hoy, recalcula esa ficha)
y la ajusta por extras respecto a la media de extras de sus comparables.

Prudencia (auditoría 12/11):
  - `excluir=[anuncio_id]`: el propio anuncio que se evalúa NO puede ser su propio comparable; si está en la
    muestra, se recalculan mediana/p25/p40/p75/confianza sin él (con la muestra guardada en `ajustes`).
  - Mediana prudente (laboratorio 13/11): con fuente de ventas, la `mediana` guardada es la cota baja de la
    mediana de la muestra (`precios.mediana_prudente`); al quitar el propio anuncio se recalcula igual.
  - Extras: si el precio sale de anuncios en venta ('pedidos'/'mixto') solo cuenta parte de la subida
    (`EXTRAS_PRUDENCIA_PEDIDOS`), y ningún extra sube el precio por encima del p75 de los comparables.
"""
from __future__ import annotations

from datetime import datetime, timezone

from ..db import conn
from . import config
from .estadistica import cuantil, media, mediana, redondear_precio
from .precios import MADRID, confianza_de, mediana_prudente, recalcular, valor_extra


def _fila(ficha_id: int, grado: str):
    with conn() as c:
        return c.execute("""select p.*, f.nicho from precios p join fichas f on f.id = p.ficha_id
                            where p.ficha_id=%s and p.grado=%s order by p.fecha desc limit 1""",
                         (ficha_id, grado)).fetchone()


def _num(v):
    return float(v) if v is not None else None


def _sin(f: dict, excluir) -> dict | None:
    """La fila `f` recalculada sin los comparables de `excluir` (ids). Igual si no estaban en la muestra o si la
    fila es antigua (sin muestra guardada). None si no queda nada."""
    aj = f["ajustes"] or {}
    muestra = aj.get("muestra")
    fuera = {str(x) for x in (excluir or []) if x}
    if not muestra or not fuera or not any(m[0] in fuera for m in muestra):
        return f
    resto = [m for m in muestra if m[0] not in fuera]
    if not resto:
        return None
    pares = [(float(m[1]), float(m[2])) for m in resto]
    st = {"mediana": mediana(pares), "media": media(pares), "p25": cuantil(pares, 0.25),
          "p40": cuantil(pares, 0.40), "p75": cuantil(pares, 0.75)}
    z = aj.get("z_mediana_ventas")
    if z and f.get("fuente") in ("ventas", "ventas_ajustadas"):
        mediana_prudente(st, pares, float(z))      # misma mediana prudente que en precios.recalcular
    escala = float(aj.get("escala") or 1.0)       # respaldo / coherencia (coherencia.py) ya aplicados a la fila
    if escala != 1.0:
        st = {k: (v * escala if v is not None else v) for k, v in st.items()}
    viejo = float(f["mediana"])
    if aj.get("correcciones") and st["mediana"] and st["mediana"] > viejo:
        # la fila estaba recortada por respaldo/coherencia (p. ej. digital ≤ con lector): quitar el propio anuncio
        # no puede saltarse ese tope
        st = {k: (v * viejo / st["mediana"] if v is not None else v) for k, v in st.items()}
    techo = aj.get("techo_backmarket")
    if techo:
        st = {k: (min(v, float(techo)) if v is not None else v) for k, v in st.items()}
    # Prudencia (12/11): quitar el propio anuncio nunca sube el valor. Con muestras pequeñas, apartar uno barato
    # disparaba la mediana (Steam Deck OLED: de 445 a 600 €). Se queda el menor de los dos.
    st = {k: (min(v, float(f[k])) if v is not None and f.get(k) is not None else v) for k, v in st.items()}
    techo_v = aj.get("techo_ventas")          # regla de Pau: con ≥ 2 ventas, nunca por encima de la más alta
    if techo_v:
        st = {k: (min(v, float(techo_v)) if v is not None else v) for k, v in st.items()}
    k = st["mediana"] / viejo if viejo else 1.0
    n_v = sum(1 for m in resto if m[3] in ("venta", "propia")) + 0.5 * sum(1 for m in resto if m[3] == "ebay")
    g = dict(f)
    g.update({x: redondear_precio(v) for x, v in st.items()})
    g["rapido"] = redondear_precio(float(f["rapido"]) * k) if f["rapido"] is not None else None
    maximo = float(f["maximo"]) * k if f["maximo"] is not None else None
    if maximo is not None and st["p75"]:
        maximo = max(maximo, st["p75"])
    if maximo is not None and techo:
        maximo = min(maximo, float(techo))
    g["maximo"] = redondear_precio(maximo)
    g["curva"] = [{**pt, "precio": redondear_precio(float(pt["precio"]) * k)} for pt in (f["curva"] or [])]
    quitados = len(muestra) - len(resto)
    g["n_comparables"] = max(len(resto), int(f["n_comparables"] or 0) - quitados)   # incluye los caros recortados
    g["comparables"] = [c for c in (f.get("comparables") or []) if c not in fuera]
    g["confianza"] = confianza_de(f.get("fuente"), g["n_comparables"], n_v, bool(aj.get("bajar_por_grado")))
    if aj.get("pocos_datos") or g["n_comparables"] < 5:
        g["confianza"] = "baja"                    # contrato: < 5 comparables ⇒ nunca se recomienda comprar
    g["excluidos"] = sorted(fuera & {m[0] for m in muestra})
    return g


def estimar(ficha_id: int, grado: str, extras: dict | None = None, excluir=None) -> dict:
    """Precio de referencia de esa ficha, grado y extras. `excluir`: id (o lista de ids) de anuncios que no
    deben contar como comparables — al evaluar una oportunidad, el propio anuncio."""
    grado = (grado or "B").upper()
    if grado not in config.GRADOS and grado != "*":
        grado = "B"
    if isinstance(excluir, str):
        excluir = [excluir]
    hoy = datetime.now(timezone.utc).astimezone(MADRID).date()
    f = _fila(ficha_id, grado)
    if f is None or f["fecha"] < hoy:
        recalcular(ficha_id)
        f = _fila(ficha_id, grado)
        if f is not None and f["fecha"] < hoy:
            f = None            # hoy ya no hay comparables: el precio de otro día está caducado, no se usa
    if f is not None and f["mediana"] is not None and excluir:
        f = _sin(f, excluir)
    # Precio manual de Pau (correcciones 'precio_ficha', 30 días): manda sobre el cálculo, fuente «manual».
    from ..correcciones import aplicar_precio_manual
    return aplicar_precio_manual(desde_fila(f, grado, extras), ficha_id, grado)


def desde_fila(f: dict | None, grado: str, extras: dict | None = None) -> dict:
    """Salida de `estimar` a partir de una fila de `precios` ya leída (con su `nicho`). Separado para el
    laboratorio de precios, que calcula las filas en memoria (recalcular(escribir=False))."""
    if f is None or f["mediana"] is None:
        return {"precio": None, "rango": [None, None], "rapido": None, "maximo": None, "confianza": "baja",
                "n_comparables": 0, "ventas_mes": 0, "dias_mediana": None, "tendencia": None, "curva": [],
                "ajustes_aplicados": {}, "comparables": [], "p40": None, "fuente": None, "grado": grado}

    aj = f["ajustes"] or {}
    coef = aj.get("coef_extras") or {}
    base = aj.get("base_extras") or {}
    nicho = f["nicho"]
    med = float(f["mediana"])
    delta, aplicados = 0.0, {}
    for k, cf in coef.items():
        x = valor_extra(k, extras, nicho, por_defecto=False)
        if x is None or k not in base:
            continue
        d = cf * (x - float(base[k]))
        if abs(d) >= 0.001:
            delta += d
            aplicados[f"extra:{k}"] = round(med * d, 2)
    tope = config.AJUSTE_EXTRAS_MAX
    if abs(delta) > tope:
        escala = tope / abs(delta)
        aplicados = {k: round(v * escala, 2) for k, v in aplicados.items()}
        delta = tope if delta > 0 else -tope
    if delta > 0:
        # subir por extras, con prudencia: si el valor sale de lo que se PIDE, solo una parte;
        # y nunca por encima del p75 de los comparables (lo que de verdad se ve en la muestra).
        de_pedidos = f.get("fuente") in ("pedidos", "mixto")
        prudente = delta * (config.EXTRAS_PRUDENCIA_PEDIDOS if de_pedidos else 1.0)
        tope_p75 = max(0.0, float(f["p75"]) / med - 1) if f["p75"] is not None and med > 0 else prudente
        nuevo = min(prudente, tope_p75)
        if nuevo < delta - 1e-9:
            escala = nuevo / delta
            aplicados = {k: round(v * escala, 2) for k, v in aplicados.items()}
            aplicados["extras_limitados"] = "p75" if tope_p75 < prudente else "pedidos"
            delta = nuevo
    factor = 1 + delta
    if grado in ("A", "C", "D"):
        aplicados[f"grado:{grado}"] = aj.get(f"grado:{grado}")
        aplicados["fuente_grado"] = (aj.get("fuente_grado") or {}).get(grado)

    def a(v):
        return redondear_precio(float(v) * factor) if v is not None else None

    curva = [{**pt, "precio": a(pt["precio"])} for pt in (f["curva"] or [])]
    return {
        "precio": a(f["mediana"]),
        "rango": [a(f["p25"]), a(f["p75"])],
        "rapido": a(f["rapido"]),
        "maximo": a(f["maximo"]),
        "confianza": f["confianza"],
        "n_comparables": f["n_comparables"],
        "ventas_mes": float(f["ventas_mes"] or 0),
        "dias_mediana": float(f["dias_mediana"]) if f["dias_mediana"] is not None else None,
        "tendencia": float(f["tendencia"]) if f["tendencia"] is not None else None,
        "curva": curva,
        "ajustes_aplicados": aplicados,
        "comparables": list(f.get("comparables") or []),
        # extra (no rompe el contrato): para el precio conservador de oportunidades (entre p40 y mediana)
        "p40": a(f["p40"]),
        "fuente": f.get("fuente"),
        "p75_comparables": _num(f["p75"]),      # tope de lo que pueden subir los extras
        "excluidos": f.get("excluidos") or [],  # comparables quitados (el propio anuncio evaluado)
        # ventas aproximadas (11/11): ventas_mes es la mejor cifra; aquí el detalle de dónde sale
        "fuente_ventas": f.get("fuente_ventas") or "reales",
        "ventas_mes_reales": _num(f.get("ventas_mes_reales")),
        "ventas_mes_est": _num(f.get("ventas_mes_est")),
        "llegadas_dia": _num(f.get("llegadas_dia")),
        "dias_venta_est": _num(f.get("dias_venta_est")),
        "ventas_aprox": (f["ajustes"] or {}).get("ventas_aprox"),   # n_nuevos, tasa_venta, confianza
        "grado": grado,
    }
