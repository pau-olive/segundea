"""Exportar para el gestor: libro + resumen trimestral (+ operaciones REBU) en CSV o XLSX.
CSV pensado para Excel en español: separador «;», coma decimal y BOM UTF-8."""
import csv
import datetime as dt
import io
from decimal import Decimal

from . import calculo as K
from .libro import libro, trimestre

COLS_LIBRO = [("fecha", "Fecha"), ("tipo", "Tipo"), ("concepto", "Concepto"), ("categoria", "Categoría"),
              ("importe", "Importe"), ("iva", "IVA"), ("base", "Base"), ("stock_id", "Artículo"),
              ("gasto_id", "Gasto"), ("justificante", "Justificante")]
COLS_OPS = [("fecha", "Fecha venta"), ("stock_id", "Artículo"), ("titulo", "Concepto"),
            ("precio_venta", "Precio venta"), ("precio_compra", "Precio compra"),
            ("costes_directos", "Costes directos"), ("margen", "Margen"), ("iva", "IVA REBU"),
            ("base_rebu", "Base REBU"), ("plataforma", "Plataforma")]
RESUMEN = [("ingresos", "Ingresos (ventas)"), ("ingresos_sin_iva", "Ingresos sin IVA"),
           ("compras", "Compras de existencias"), ("consumo_existencias", "Consumo de existencias (coste vendido)"),
           ("gastos_venta", "Gastos de venta (comisiones y envíos)"), ("gastos", "Otros gastos (total)"),
           ("gastos_deducibles_sin_iva", "Otros gastos deducibles sin IVA"), ("margen_rebu", "Margen REBU positivo"),
           ("margen_negativo", "Márgenes negativos (no compensan)"), ("iva_rebu", "IVA REBU devengado"),
           ("iva_soportado", "IVA soportado deducible"), ("existencias_cierre", "Existencias al cierre (a coste)")]


def _trimestres(anio: int, t: int | None) -> list[dict]:
    return [trimestre(anio, x) for x in ([t] if t else [1, 2, 3, 4])]


def _resumen_filas(tr: dict) -> list[tuple[str, object]]:
    filas = [(et, tr[k]) for k, et in RESUMEN]
    filas += [("Modelo 303 (orientativo): resultado", tr["m303"]["resultado"]),
              ("Modelo 130 (orientativo): rendimiento acumulado", tr["m130"]["rendimiento_acumulado"]),
              ("Modelo 130 (orientativo): pagos anteriores", tr["m130"]["pagos_anteriores"]),
              ("Modelo 130 (orientativo): a pagar", tr["m130"]["pago"]),
              ("Plazo de presentación", tr["plazo_efectivo"])]
    return filas


def _periodo(anio: int, t: int | None) -> tuple[dt.date, dt.date]:
    if t:
        ini, fin = K.rango_trimestre(anio, t)
    else:
        ini, fin = dt.date(anio, 1, 1), dt.date(anio + 1, 1, 1)
    return ini, fin - dt.timedelta(days=1)


def _txt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, Decimal):
        return f"{v:.2f}".replace(".", ",")
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    return str(v)


def a_csv(anio: int, t: int | None = None) -> bytes:
    ini, fin = _periodo(anio, t)
    lib = libro(ini, fin)
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow([f"Segundea · contabilidad ORIENTATIVA {anio}{f' T{t}' if t else ''} (la revisa el gestor)"])
    w.writerow([])
    w.writerow(["LIBRO DE INGRESOS Y GASTOS"])
    w.writerow([et for _, et in COLS_LIBRO])
    for i in lib["items"]:
        w.writerow([_txt(i.get(k)) for k, _ in COLS_LIBRO])
    for tr in _trimestres(anio, t):
        w.writerow([])
        w.writerow([f"RESUMEN {anio} T{tr['t']}"])
        for et, v in _resumen_filas(tr):
            w.writerow([et, _txt(v)])
        w.writerow([])
        w.writerow([f"OPERACIONES REBU {anio} T{tr['t']}"])
        w.writerow([et for _, et in COLS_OPS])
        for o in tr["operaciones"]:
            w.writerow([_txt(o.get(k)) for k, _ in COLS_OPS])
    return ("﻿" + out.getvalue()).encode("utf-8")


def a_xlsx(anio: int, t: int | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    ini, fin = _periodo(anio, t)
    lib = libro(ini, fin)
    trs = _trimestres(anio, t)
    wb = Workbook()
    negrita = Font(bold=True)
    euros = '#,##0.00 "€"'

    def hoja(ws, cols, filas):
        ws.append([et for _, et in cols])
        for celda in ws[1]:
            celda.font = negrita
        for f in filas:
            ws.append([float(v) if isinstance(v, Decimal) else v for v in (f.get(k) for k, _ in cols)])
        for col, (k, _) in enumerate(cols, start=1):
            ancho = 40 if k in ("concepto", "titulo", "justificante") else 14
            ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = ancho
            if k in ("importe", "iva", "base", "precio_venta", "precio_compra", "costes_directos", "margen",
                     "base_rebu"):
                for fila in ws.iter_rows(min_row=2, min_col=col, max_col=col):
                    fila[0].number_format = euros
        ws.freeze_panes = "A2"

    ws = wb.active
    ws.title = "Libro"
    hoja(ws, COLS_LIBRO, lib["items"])
    ws = wb.create_sheet("Resumen")
    ws.append([f"Contabilidad ORIENTATIVA {anio}{f' T{t}' if t else ''} — la revisa el gestor"])
    ws["A1"].font = negrita
    ws.append(["Concepto"] + [f"T{tr['t']}" for tr in trs])
    for celda in ws[2]:
        celda.font = negrita
    filas = [_resumen_filas(tr) for tr in trs]
    for i, (et, _) in enumerate(filas[0]):
        valores = [f[i][1] for f in filas]
        ws.append([et] + [float(v) if isinstance(v, Decimal) else v for v in valores])
        for celda in ws[ws.max_row][1:]:
            if not isinstance(celda.value, (dt.date, str)):
                celda.number_format = euros
    ws.column_dimensions["A"].width = 48
    ws = wb.create_sheet("Operaciones REBU")
    hoja(ws, COLS_OPS, [o for tr in trs for o in tr["operaciones"]])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
