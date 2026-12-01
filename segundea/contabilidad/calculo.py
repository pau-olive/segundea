"""Cálculos fiscales PUROS (sin base de datos), todos con Decimal y redondeo a céntimos (ROUND_HALF_UP).

ORIENTATIVO. Es una ayuda para preparar los papeles; los importes que se presentan los revisa y decide
el gestor. No sustituye el asesoramiento fiscal.

Referencias (España, autónomo en estimación directa con bienes usados):
- IVA, régimen especial de bienes usados (REBU), art. 135-139 LIVA, método «operación a operación»:
  base imponible = margen de beneficio de cada venta; el IVA va DENTRO del margen, así que
  IVA = margen × 21/121 (tipo general 21 %). Si el margen es ≤ 0, el IVA de esa operación es 0 y
  esa pérdida NO compensa márgenes positivos de otras operaciones.
  Aquí margen = precio de venta − (precio de compra + costes directos del artículo: envío de entrada y
  arreglo), como pide el contrato. Ojo: el art. 137 LIVA habla del «precio de compra»; si el gestor
  prefiere no sumar los costes directos, se cambia en `margen_rebu`.
- Modelo 303: IVA devengado (REBU) del trimestre − IVA soportado deducible (solo el de la tabla `gastos`:
  las compras REBU a particulares no llevan IVA deducible). Si sale negativo es «a compensar».
- Modelo 130: 20 % del rendimiento neto ACUMULADO desde el 1 de enero hasta el fin del trimestre
  (ingresos sin IVA − gastos deducibles sin IVA) menos lo que salió a pagar en los trimestres anteriores
  del año; nunca negativo. No resta retenciones (no hay en esta actividad).
- DAC7 (Directiva 2021/514, en España RD 117/2024): la plataforma informa del vendedor si en el año hace
  30 ventas o más, o cobra 2.000 € o más. Avisamos al 80 % de cualquiera de los dos umbrales.
- Plazos de presentación trimestral (303 y 130): 1-20 de abril, julio y octubre, y 1-30 de enero.
  Si el último día es sábado o domingo, pasa al lunes (no se miran festivos).
"""
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
CERO = Decimal("0.00")
TIPO_IVA = Decimal("21")
FRACCION_REBU = TIPO_IVA / (Decimal("100") + TIPO_IVA)     # 21/121
TIPO_130 = Decimal("0.20")
DAC7_VENTAS = 30
DAC7_IMPORTE = Decimal("2000")
DAC7_AVISO = Decimal("0.80")
PLAZOS = {1: (4, 20), 2: (7, 20), 3: (10, 20), 4: (1, 30)}     # mes y día del último día de plazo


def d(x) -> Decimal:
    """A Decimal sin pasar por float (los numeric de Postgres ya llegan como Decimal)."""
    if x is None:
        return CERO
    if isinstance(x, Decimal):
        return x
    if isinstance(x, float):
        return Decimal(repr(x))
    return Decimal(str(x))


def cent(x) -> Decimal:
    return d(x).quantize(CENT, rounding=ROUND_HALF_UP)


# ───────────── IVA REBU ─────────────
def margen_rebu(precio_venta, precio_compra, costes_directos=0) -> Decimal:
    """margen = precio_venta − (precio_compra + costes directos del artículo)."""
    return cent(d(precio_venta) - d(precio_compra) - d(costes_directos))


def iva_rebu(margen) -> Decimal:
    """IVA incluido en el margen de UNA operación: margen × 21/121 si margen > 0; si no, 0."""
    m = d(margen)
    return cent(m * FRACCION_REBU) if m > 0 else CERO


def operacion_rebu(precio_venta, precio_compra, costes_directos=0) -> dict:
    """Una venta en REBU: margen, IVA (redondeado en la operación), base imponible (margen − IVA, o 0)
    e ingreso sin IVA (precio de venta − IVA), que es lo que cuenta para el 130."""
    m = margen_rebu(precio_venta, precio_compra, costes_directos)
    iva = iva_rebu(m)
    return {"margen": m, "iva": iva, "base_rebu": cent(m - iva) if m > 0 else CERO,
            "ingreso_sin_iva": cent(d(precio_venta) - iva)}


# ───────────── trimestres y plazos ─────────────
def trimestre_de(fecha: dt.date) -> int:
    return (fecha.month - 1) // 3 + 1


def rango_trimestre(anio: int, t: int) -> tuple[dt.date, dt.date]:
    """[inicio, fin) del trimestre natural."""
    if t not in (1, 2, 3, 4):
        raise ValueError("el trimestre va de 1 a 4")
    ini = dt.date(anio, 3 * (t - 1) + 1, 1)
    fin = dt.date(anio + 1, 1, 1) if t == 4 else dt.date(anio, 3 * t + 1, 1)
    return ini, fin


def plazo(anio: int, t: int) -> dt.date:
    """Último día nominal de presentación del 303/130 del trimestre (el del T4 es en enero del año siguiente)."""
    mes, dia = PLAZOS[t]
    return dt.date(anio + 1 if t == 4 else anio, mes, dia)


def plazo_efectivo(anio: int, t: int) -> dt.date:
    """Si el último día cae en sábado o domingo, se presenta hasta el lunes siguiente."""
    p = plazo(anio, t)
    while p.weekday() >= 5:
        p += dt.timedelta(days=1)
    return p


def proximo_plazo(hoy: dt.date) -> dict:
    """El siguiente plazo trimestral que vence a partir de `hoy` (para los avisos de 10 días antes)."""
    for anio in (hoy.year - 1, hoy.year):
        for t in (1, 2, 3, 4):
            if plazo_efectivo(anio, t) >= hoy:
                p = plazo_efectivo(anio, t)
                return {"anio": anio, "t": t, "plazo": plazo(anio, t), "plazo_efectivo": p,
                        "dias": (p - hoy).days}
    raise AssertionError("inalcanzable")


# ───────────── modelos ─────────────
def m303(iva_rebu_trimestre, iva_soportado_deducible) -> dict:
    """303 orientativo: IVA REBU devengado − IVA soportado deducible. Negativo ⇒ a compensar."""
    r = cent(d(iva_rebu_trimestre) - d(iva_soportado_deducible))
    return {"devengado": cent(iva_rebu_trimestre), "deducible": cent(iva_soportado_deducible), "resultado": r,
            "tipo": "a_ingresar" if r > 0 else ("a_compensar" if r < 0 else "cero")}


def m130(ingresos_acumulados, gastos_acumulados, pagos_anteriores) -> dict:
    """130 orientativo: 20 % × (ingresos − gastos deducibles, acumulados del año, sin IVA)
    − pagos de los trimestres anteriores del año; nunca negativo."""
    rend = cent(d(ingresos_acumulados) - d(gastos_acumulados))
    bruto = cent(TIPO_130 * rend) if rend > 0 else CERO
    pago = cent(bruto - d(pagos_anteriores))
    return {"ingresos_acumulados": cent(ingresos_acumulados), "gastos_acumulados": cent(gastos_acumulados),
            "rendimiento_acumulado": rend, "cuota_acumulada": bruto, "pagos_anteriores": cent(pagos_anteriores),
            "pago": pago if pago > 0 else CERO}


def dac7_estado(n_ventas: int, importe) -> dict:
    """«supera» si llega a 30 ventas o 2.000 €; «cerca» al 80 % de cualquiera; si no, «lejos»."""
    imp = cent(importe)
    if n_ventas >= DAC7_VENTAS or imp >= DAC7_IMPORTE:
        estado = "supera"
    elif n_ventas >= DAC7_AVISO * DAC7_VENTAS or imp >= DAC7_AVISO * DAC7_IMPORTE:
        estado = "cerca"
    else:
        estado = "lejos"
    return {"ventas": n_ventas, "importe": imp, "estado": estado, "aviso": estado != "lejos",
            "umbral_ventas": DAC7_VENTAS, "umbral_importe": cent(DAC7_IMPORTE),
            "pct_ventas": cent(Decimal(n_ventas) * 100 / DAC7_VENTAS),
            "pct_importe": cent(imp * 100 / DAC7_IMPORTE)}
