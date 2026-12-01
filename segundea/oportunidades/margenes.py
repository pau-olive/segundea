"""Márgenes por nicho y subnicho (ajuste `margenes`, migración 130) y precio mínimo de venta.

margen_de(ficha_id | nicho, grado=None, extras=None) -> dict
    {"clave": 'mandos'|'consolas'|..|'_defecto'|'global', "nicho", "subnicho",
     "neto_min", "rent_min", "rent_objetivo", "solo_con_arreglo", "neto_min_arreglo"}
    Orden de respaldo: subnicho → nicho → `_defecto` → ajustes globales beneficio_min/rentabilidad_min.
    Subnichos (salen de la ficha): 'mandos' (DualSense, Joy-Con, Pro Controller, mando Xbox…),
    'tablets' (iPad, Galaxy Tab…), 'lego_precintado' (Lego grado A sin montar).
    neto_min_arreglo (vía B): el de la entrada si lo trae; si no, neto_min cuando el subnicho es
    «solo con arreglo» (mandos: el arreglo ES el negocio) y neto_min + (beneficio_min_arreglo − beneficio_min)
    en el resto (con los ajustes de serie, +20 €: el arreglo tiene que compensar el trabajo y el riesgo).

precio_minimo_venta(stock_id) -> float
    Precio de venta más bajo que aún deja `neto_min` sobre lo que costó (compra + envío + arreglo),
    descontando comisión, envío de venta e IVA REBU como `api/rutas/cuentas.cuentas_venta`.
"""
from __future__ import annotations

import math

from ..db import conn

MODELOS_MANDO = ("dualsense", "dualshock", "joy-con", "joycon", "pro-controller", "mando")
GLOBALES = {"beneficio_min": 30, "beneficio_min_arreglo": 50, "rentabilidad_min": 0.20}
OBJETIVO_DEFECTO = 0.25


def subnicho_de(ficha: dict | None, nicho: str | None, grado: str | None, extras: dict | None) -> str | None:
    if not ficha:
        return None
    modelo = (ficha.get("modelo") or "").lower()
    nicho = nicho or ficha.get("nicho")
    if nicho == "consolas" and modelo.startswith(MODELOS_MANDO):
        return "mandos"
    if modelo.startswith("ipad") or modelo.startswith("galaxy-tab") or "tablet" in modelo or nicho == "tablets":
        return "tablets"
    if nicho == "lego" and grado == "A" and not (extras or {}).get("montado"):
        return "lego_precintado"
    return None


def resolver(margenes: dict, globales: dict, nicho: str | None, subnicho: str | None) -> dict:
    """Pura: mezcla subnicho → nicho → _defecto → globales."""
    margenes = margenes if isinstance(margenes, dict) else {}
    g = {**GLOBALES, **{k: v for k, v in (globales or {}).items() if v is not None}}
    base = {"neto_min": float(g["beneficio_min"]), "rent_min": float(g["rentabilidad_min"]),
            "rent_objetivo": max(OBJETIVO_DEFECTO, float(g["rentabilidad_min"])), "solo_con_arreglo": False}
    clave = "global"
    capas = [("_defecto", margenes.get("_defecto")), (nicho, margenes.get(nicho) if nicho else None),
             (subnicho, margenes.get(subnicho) if subnicho else None)]
    m = dict(base)
    for nombre, capa in capas:
        if isinstance(capa, dict):
            m.update({k: v for k, v in capa.items() if v is not None})
            clave = nombre
    m["neto_min"], m["rent_min"] = float(m["neto_min"]), float(m["rent_min"])
    m["rent_objetivo"] = max(float(m["rent_objetivo"]), m["rent_min"])
    m["solo_con_arreglo"] = bool(m.get("solo_con_arreglo"))
    if m.get("neto_min_arreglo") is None:
        extra = max(0.0, float(g["beneficio_min_arreglo"]) - float(g["beneficio_min"]))
        m["neto_min_arreglo"] = m["neto_min"] if m["solo_con_arreglo"] else m["neto_min"] + extra
    m["neto_min_arreglo"] = float(m["neto_min_arreglo"])
    m.update({"clave": clave, "nicho": nicho, "subnicho": subnicho})
    return m


def _leer(c) -> tuple[dict, dict]:
    filas = {r["clave"]: r["valor"] for r in c.execute(
        "select clave, valor from ajustes where clave = any(%s)",
        (["margenes", *GLOBALES],)).fetchall()}
    return filas.get("margenes") or {}, {k: filas.get(k) for k in GLOBALES}


def margen_de(ficha_o_nicho: int | str | None, grado: str | None = None, extras: dict | None = None,
              *, _c=None, _ajustes: tuple[dict, dict] | None = None) -> dict:
    def hacer(c):
        ficha, nicho = None, None
        if isinstance(ficha_o_nicho, int) or (isinstance(ficha_o_nicho, str) and ficha_o_nicho.isdigit()):
            ficha = c.execute("select id, nicho, modelo, clave from fichas where id=%s",
                              (int(ficha_o_nicho),)).fetchone()
            nicho = ficha["nicho"] if ficha else None
        else:
            nicho = ficha_o_nicho
        margenes, globales = _ajustes or _leer(c)
        return resolver(margenes, globales, nicho, subnicho_de(ficha, nicho, grado, extras))
    if _c is not None:
        return hacer(_c)
    with conn() as c:
        return hacer(c)


def minimo_para_neto(coste: float, compra: float, neto_min: float, *, comision_pct: float = 0.0,
                     envio_venta: float = 0.0, iva: bool = True) -> float:
    """Pura: menor precio P (entero, hacia arriba) con P − coste − comisión(P) − envío_venta − IVA REBU ≥ neto_min."""
    def neto(p):
        iva_r = 21 / 121 * max(0.0, p - compra) if iva else 0.0
        return p - coste - comision_pct * p - envio_venta - iva_r
    lo, hi = 0.0, max(10.0, (coste + neto_min + envio_venta) * 3)
    while neto(hi) < neto_min:
        hi *= 2
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if neto(mid) >= neto_min else (mid, hi)
    return float(math.ceil(hi - 1e-9))


def precio_minimo_venta(stock_id: int) -> float:
    with conn() as c:
        s = c.execute("""select s.*, a.extras, coalesce(f.nicho, a.nicho) as nicho_x from stock s
                         left join anuncios a on a.id = s.anuncio_id left join fichas f on f.id = s.ficha_id
                         where s.id = %s""", (stock_id,)).fetchone()
        if not s:
            raise ValueError(f"no existe el stock {stock_id}")
        m = margen_de(s["ficha_id"] if s["ficha_id"] else s["nicho_x"], s["grado"], s["extras"] or {}, _c=c)
        aj = {r["clave"]: r["valor"] for r in c.execute(
            "select clave, valor from ajustes where clave in ('comision_venta_pct','iva_rebu')").fetchall()}
    compra = float(s["precio_compra"] or 0)
    coste = compra + float(s["coste_envio"] or 0) + float(s["coste_arreglo"] or 0)
    pct = aj.get("comision_venta_pct")
    return minimo_para_neto(coste, compra, m["neto_min"],
                            comision_pct=float(pct) if isinstance(pct, (int, float)) else 0.0,
                            envio_venta=float(s["envio_venta"] or 0),
                            iva=True if aj.get("iva_rebu") is None else bool(aj["iva_rebu"]))
