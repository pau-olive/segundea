"""Contabilidad desde la base: libro de ingresos y gastos, trimestre (REBU, 303, 130), año y DAC7.

ORIENTATIVO: lo revisa el gestor. Las fórmulas están explicadas en `calculo.py`.

De dónde sale cada cosa:
- Ingresos: cada pieza de `stock` vendida (estado 'vendido' con precio_venta), en la fecha de `vendido_en`
  (hora de España). Importe = precio de venta; IVA = IVA REBU de esa operación; base = importe − IVA.
- Compras (gasto de existencias): cada pieza de `stock` comprada (todas salvo 'devuelto', que se deshizo),
  en la fecha de `comprado_en`. Importe = precio_compra + coste_envio (de entrada) + coste_arreglo; sin IVA
  deducible (compra REBU a particular).
- Gastos de la venta: comisión de la plataforma y envío pagado por mí (`comision`, `envio_venta` del stock).
- Otros gastos: la tabla `gastos` (base = importe − IVA soportado; solo los `deducible` cuentan para 303/130).
- Para el 130 lo que se resta de las existencias es el CONSUMO (compras − variación de existencias), es decir,
  el coste de lo vendido o perdido en el periodo: comprar mucho en un trimestre no da pérdidas ficticias.
  Las `compras` del periodo se dan aparte, a título informativo, junto con las existencias al cierre.
"""
import datetime as dt
from decimal import Decimal

from ..db import conn
from . import calculo as K

TZ = "Europe/Madrid"


def _rango(desde: dt.date | None, hasta: dt.date | None) -> tuple[dt.date, dt.date]:
    """[desde, hasta] inclusivo → [desde, hasta+1) para las consultas."""
    return desde or dt.date(2000, 1, 1), (hasta or dt.date(2100, 1, 1)) + dt.timedelta(days=1)


def _costes_directos(s: dict) -> Decimal:
    return K.d(s["coste_envio"]) + K.d(s["coste_arreglo"])


def operaciones(c, desde: dt.date, hasta_excl: dt.date) -> list[dict]:
    """Ventas del periodo [desde, hasta_excl) con su cálculo REBU, una a una."""
    filas = c.execute(f"""
        select s.id as stock_id, s.titulo, s.precio_venta, s.precio_compra, s.coste_envio, s.coste_arreglo,
               s.comision, s.envio_venta, s.factura_venta, s.factura_compra,
               (s.vendido_en at time zone '{TZ}')::date as fecha,
               (s.comprado_en at time zone '{TZ}')::date as fecha_compra,
               coalesce(s.plataforma_venta, s.plataformas -> -1 ->> 'plataforma') as plataforma
        from stock s
        where s.estado = 'vendido' and s.precio_venta is not null and s.vendido_en is not null
          and s.vendido_en >= (%s::date)::timestamp at time zone '{TZ}'
          and s.vendido_en <  (%s::date)::timestamp at time zone '{TZ}'
        order by s.vendido_en, s.id""", (desde, hasta_excl)).fetchall()
    ops = []
    for s in filas:
        directos = _costes_directos(s)
        r = K.operacion_rebu(s["precio_venta"], s["precio_compra"], directos)
        ops.append({"stock_id": s["stock_id"], "fecha": s["fecha"], "fecha_compra": s["fecha_compra"],
                    "titulo": s["titulo"], "precio_venta": K.cent(s["precio_venta"]),
                    "precio_compra": K.cent(s["precio_compra"]), "costes_directos": K.cent(directos),
                    "coste_total": K.cent(K.d(s["precio_compra"]) + directos),
                    "comision": K.cent(s["comision"]), "envio_venta": K.cent(s["envio_venta"]),
                    "plataforma": s["plataforma"], "factura_venta": s["factura_venta"], **r})
    return ops


def _compras(c, desde: dt.date, hasta_excl: dt.date) -> list[dict]:
    return c.execute(f"""
        select s.id as stock_id, s.titulo, s.precio_compra, s.coste_envio, s.coste_arreglo, s.factura_compra,
               (s.comprado_en at time zone '{TZ}')::date as fecha
        from stock s where s.estado <> 'devuelto'
          and s.comprado_en >= (%s::date)::timestamp at time zone '{TZ}'
          and s.comprado_en <  (%s::date)::timestamp at time zone '{TZ}'
        order by s.comprado_en, s.id""", (desde, hasta_excl)).fetchall()


def _gastos(c, desde: dt.date, hasta_excl: dt.date) -> list[dict]:
    return c.execute("select * from gastos where fecha >= %s and fecha < %s order by fecha, id",
                     (desde, hasta_excl)).fetchall()


def libro(desde: dt.date | None = None, hasta: dt.date | None = None, tipo: str | None = None) -> dict:
    """Libro de ingresos y gastos (criterio de caja: cada cosa en su fecha). `tipo`: 'ingreso' | 'gasto'."""
    ini, fin = _rango(desde, hasta)
    items = []
    with conn() as c:
        ops = operaciones(c, ini, fin)
        compras = _compras(c, ini, fin)
        gastos = _gastos(c, ini, fin)
    for o in ops:
        items.append({"fecha": o["fecha"], "tipo": "ingreso", "concepto": f"Venta: {o['titulo']}",
                      "categoria": "venta", "importe": o["precio_venta"], "iva": o["iva"],
                      "base": o["ingreso_sin_iva"], "stock_id": o["stock_id"], "gasto_id": None,
                      "justificante": o["factura_venta"], "plataforma": o["plataforma"]})
        for campo, cat, texto in (("comision", "comisiones", "Comisión de venta"),
                                  ("envio_venta", "envios", "Envío de venta")):
            if o[campo] > 0:
                items.append({"fecha": o["fecha"], "tipo": "gasto", "concepto": f"{texto}: {o['titulo']}",
                              "categoria": cat, "importe": o[campo], "iva": K.CERO, "base": o[campo],
                              "stock_id": o["stock_id"], "gasto_id": None, "justificante": None})
    for s in compras:
        imp = K.cent(K.d(s["precio_compra"]) + _costes_directos(s))
        items.append({"fecha": s["fecha"], "tipo": "gasto", "concepto": f"Compra: {s['titulo']}",
                      "categoria": "existencias", "importe": imp, "iva": K.CERO, "base": imp,
                      "stock_id": s["stock_id"], "gasto_id": None, "justificante": s["factura_compra"]})
    for g in gastos:
        imp, iva = K.cent(g["importe"]), K.cent(g["iva_soportado"])
        items.append({"fecha": g["fecha"], "tipo": "gasto", "concepto": g["concepto"], "categoria": g["categoria"],
                      "importe": imp, "iva": iva, "base": K.cent(imp - iva), "stock_id": g["stock_id"],
                      "gasto_id": g["id"], "justificante": g["justificante"], "deducible": g["deducible"],
                      "proveedor": g["proveedor"]})
    if tipo:
        items = [i for i in items if i["tipo"] == tipo]
    items.sort(key=lambda i: (i["fecha"], i["tipo"] != "ingreso", i["stock_id"] or 0, i["gasto_id"] or 0))
    ing = [i for i in items if i["tipo"] == "ingreso"]
    gas = [i for i in items if i["tipo"] == "gasto"]
    s = lambda xs, k: K.cent(sum((x[k] for x in xs), K.CERO))  # noqa: E731
    totales = {"ingresos": s(ing, "importe"), "iva_repercutido": s(ing, "iva"), "base_ingresos": s(ing, "base"),
               "gastos": s(gas, "importe"), "iva_soportado": s(gas, "iva"), "base_gastos": s(gas, "base"),
               "n_ingresos": len(ing), "n_gastos": len(gas)}
    totales["resultado_caja"] = K.cent(totales["base_ingresos"] - totales["base_gastos"])
    return {"desde": ini, "hasta": fin - dt.timedelta(days=1), "items": items, "totales": totales}


def _periodo(c, ini: dt.date, fin: dt.date) -> dict:
    """Cifras de un periodo [ini, fin) para REBU, 303 y 130."""
    ops = operaciones(c, ini, fin)
    compras = _compras(c, ini, fin)
    gastos = _gastos(c, ini, fin)
    # consumo de existencias: coste de lo vendido o perdido en el periodo (perdido: en la fecha de compra
    # si no hay otra; no tenemos fecha de la pérdida)
    perdidos = c.execute(f"""select coalesce(sum(precio_compra + coste_envio + coste_arreglo), 0) as t from stock
        where estado = 'perdido' and comprado_en >= (%s::date)::timestamp at time zone '{TZ}'
          and comprado_en < (%s::date)::timestamp at time zone '{TZ}'""", (ini, fin)).fetchone()["t"]
    ded = [g for g in gastos if g["deducible"]]
    r = {
        "ingresos": K.cent(sum((o["precio_venta"] for o in ops), K.CERO)),
        "ingresos_sin_iva": K.cent(sum((o["ingreso_sin_iva"] for o in ops), K.CERO)),
        "compras": K.cent(sum((K.d(s["precio_compra"]) + _costes_directos(s) for s in compras), K.CERO)),
        "consumo_existencias": K.cent(sum((o["coste_total"] for o in ops), K.CERO) + K.d(perdidos)),
        "gastos_venta": K.cent(sum((o["comision"] + o["envio_venta"] for o in ops), K.CERO)),
        "gastos": K.cent(sum((K.d(g["importe"]) for g in gastos), K.CERO)),
        "gastos_deducibles_sin_iva": K.cent(sum((K.d(g["importe"]) - K.d(g["iva_soportado"]) for g in ded),
                                                K.CERO)),
        "margen_rebu": K.cent(sum((o["margen"] for o in ops if o["margen"] > 0), K.CERO)),
        "margen_negativo": K.cent(sum((o["margen"] for o in ops if o["margen"] <= 0), K.CERO)),
        "iva_rebu": K.cent(sum((o["iva"] for o in ops), K.CERO)),
        "iva_soportado": K.cent(sum((K.d(g["iva_soportado"]) for g in ded), K.CERO)),
        "n_ventas": len(ops),
    }
    r["gastos_130"] = K.cent(r["consumo_existencias"] + r["gastos_venta"] + r["gastos_deducibles_sin_iva"])
    r["operaciones"] = ops
    return r


def _existencias(c, al: dt.date) -> Decimal:
    """Valor (a coste) de lo que tengo sin vender al cierre del día anterior a `al`."""
    return K.cent(c.execute(f"""select coalesce(sum(precio_compra + coste_envio + coste_arreglo), 0) as t from stock
        where estado not in ('devuelto','perdido') and comprado_en < (%s::date)::timestamp at time zone '{TZ}'
          and not (estado = 'vendido' and vendido_en < (%s::date)::timestamp at time zone '{TZ}')""",
                                (al, al)).fetchone()["t"])


def trimestre(anio: int, t: int) -> dict:
    """Trimestre natural: REBU operación a operación, 303 y 130 orientativos y plazo de presentación.
    Es lo mismo que devuelve GET /api/contabilidad/trimestre (y lo usan los avisos)."""
    ini, fin = K.rango_trimestre(anio, t)
    with conn() as c:
        p = _periodo(c, ini, fin)
        # 130: acumulado desde el 1 de enero; los pagos anteriores son los que salen de este mismo cálculo
        pagos, ing_ac, gas_ac = K.CERO, K.CERO, K.CERO
        m130 = None
        for tt in range(1, t + 1):
            pt = p if tt == t else _periodo(c, *K.rango_trimestre(anio, tt))
            ing_ac += pt["ingresos_sin_iva"]
            gas_ac += pt["gastos_130"]
            m130 = K.m130(ing_ac, gas_ac, pagos)
            pagos += m130["pago"]
        existencias = _existencias(c, fin)
    ops = p.pop("operaciones")
    return {"anio": anio, "t": t, "desde": ini, "hasta": fin - dt.timedelta(days=1), **p,
            "existencias_cierre": existencias,
            "m303": K.m303(p["iva_rebu"], p["iva_soportado"]), "m130": m130,
            "operaciones": ops, "plazo": K.plazo(anio, t), "plazo_efectivo": K.plazo_efectivo(anio, t),
            "orientativo": True}


def dac7(anio: int) -> list[dict]:
    """Ventas por plataforma en el año (para DAC7). Plataforma = la guardada al vender (`plataforma_venta`),
    o la última publicada si no se guardó; las ventas en mano ('en_mano') y sin plataforma no cuentan."""
    ini, fin = dt.date(anio, 1, 1), dt.date(anio + 1, 1, 1)
    with conn() as c:
        ops = operaciones(c, ini, fin)
    por: dict[str, list] = {}
    for o in ops:
        if o["plataforma"] and o["plataforma"] != "en_mano":
            por.setdefault(o["plataforma"], []).append(o["precio_venta"])
    return [{"plataforma": pl, **K.dac7_estado(len(v), sum(v, K.CERO))} for pl, v in sorted(por.items())]


def anio(anio_: int) -> dict:
    """Los 4 trimestres (sin el detalle de operaciones), el total del año y DAC7 por plataforma."""
    trims = []
    for t in (1, 2, 3, 4):
        tr = trimestre(anio_, t)
        tr.pop("operaciones")
        trims.append(tr)
    claves = ("ingresos", "ingresos_sin_iva", "compras", "consumo_existencias", "gastos_venta", "gastos",
              "gastos_deducibles_sin_iva", "gastos_130", "margen_rebu", "margen_negativo", "iva_rebu",
              "iva_soportado", "n_ventas")
    total = {k: (sum(x[k] for x in trims) if k == "n_ventas" else K.cent(sum((x[k] for x in trims), K.CERO)))
             for k in claves}
    total["m303_resultado"] = K.cent(sum((x["m303"]["resultado"] for x in trims), K.CERO))
    total["m130_pagos"] = K.cent(sum((x["m130"]["pago"] for x in trims), K.CERO))
    total["rendimiento_neto"] = trims[-1]["m130"]["rendimiento_acumulado"]
    return {"anio": anio_, "trimestres": trims, "total": total, "dac7": dac7(anio_), "orientativo": True}
