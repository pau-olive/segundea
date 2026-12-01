"""Cálculos de contabilidad (puros, sin base). Cada cifra está hecha a mano en el comentario."""
import datetime as dt
from decimal import Decimal as D

from segundea.contabilidad import calculo as K


def test_venta_margen_positivo():
    # compra 200 + envío 7 + arreglo 8 = 215; venta 300 → margen 85
    # IVA = 85 × 21/121 = 14,7520… → 14,75 ; base REBU = 85 − 14,75 = 70,25 ; ingreso sin IVA = 300 − 14,75
    r = K.operacion_rebu(300, 200, 15)
    assert r == {"margen": D("85.00"), "iva": D("14.75"), "base_rebu": D("70.25"), "ingreso_sin_iva": D("285.25")}


def test_venta_margen_negativo():
    # compra 250 + envío 7 = 257; venta 240 → margen −17 → IVA 0, base 0; el ingreso sin IVA es la venta entera
    r = K.operacion_rebu(240, 250, 7)
    assert r == {"margen": D("-17.00"), "iva": D("0.00"), "base_rebu": D("0.00"), "ingreso_sin_iva": D("240.00")}


def test_margen_cero_y_redondeo_a_centimos():
    assert K.iva_rebu(0) == D("0.00")
    # 150 × 21/121 = 26,03305… → 26,03 ; 200 × 21/121 = 34,7107… → 34,71 ; 1 × 21/121 = 0,1735… → 0,17
    assert K.iva_rebu(150) == D("26.03") and K.iva_rebu(200) == D("34.71") and K.iva_rebu(1) == D("0.17")
    # 0,03 × 21/121 = 0,0052… → 0,01 (redondeo a la mitad hacia arriba: 0,005 sube)
    assert K.iva_rebu(D("0.03")) == D("0.01")
    # floats no meten basura: 0,1 + 0,2 vía Decimal(repr)
    assert K.margen_rebu(0.3, 0.1, 0.2) == D("0.00")


def test_gasto_con_iva_en_303():
    # IVA REBU del trimestre 14,75 − IVA soportado de una herramienta de 121 € (21 € de IVA) = −6,25 a compensar
    r = K.m303(D("14.75"), D("21"))
    assert r["resultado"] == D("-6.25") and r["tipo"] == "a_compensar"
    assert K.m303(D("26.03"), 0)["tipo"] == "a_ingresar"


def test_130_trimestres_acumulados():
    # T1: ingresos sin IVA 285,25; gastos 215 (coste vendido) + 100 (herramienta sin IVA) = 315 → −29,75 → 0
    t1 = K.m130(D("285.25"), D("315"), 0)
    assert t1["rendimiento_acumulado"] == D("-29.75") and t1["pago"] == D("0.00")
    # T2 acumulado: 285,25 + 373,97 = 659,22 ; 315 + 250 + 80 = 645 → 14,22 × 20 % = 2,844 → 2,84
    t2 = K.m130(D("659.22"), D("645"), t1["pago"])
    assert t2["rendimiento_acumulado"] == D("14.22") and t2["pago"] == D("2.84")
    # T3 acumulado: 659,22 + 465,29 + 240 = 1.364,51 ; 645 + 557 = 1.202 → 162,51 × 20 % = 32,502 → 32,50
    #   menos lo pagado en T2 (2,84) → 29,66
    t3 = K.m130(D("1364.51"), D("1202"), t1["pago"] + t2["pago"])
    assert t3["cuota_acumulada"] == D("32.50") and t3["pago"] == D("29.66")
    # T4 sin movimiento: 32,50 − (2,84 + 29,66) = 0
    t4 = K.m130(D("1364.51"), D("1202"), D("32.50"))
    assert t4["pago"] == D("0.00")
    # nunca negativo aunque se haya pagado de más
    assert K.m130(D("100"), D("90"), D("50"))["pago"] == D("0.00")


def test_dac7_cerca_del_umbral():
    assert K.dac7_estado(23, D("1599.99"))["estado"] == "lejos"
    assert K.dac7_estado(24, D("100"))["estado"] == "cerca"           # 80 % de 30 ventas
    assert K.dac7_estado(5, D("1600"))["estado"] == "cerca"            # 80 % de 2.000 €
    assert K.dac7_estado(29, D("1999.99"))["estado"] == "cerca"
    assert K.dac7_estado(30, D("10"))["estado"] == "supera"
    r = K.dac7_estado(3, D("2000.00"))
    assert r["estado"] == "supera" and r["aviso"] and r["pct_importe"] == D("100.00")


def test_trimestres_y_plazos():
    assert K.trimestre_de(dt.date(2026, 11, 8)) == 4
    assert K.rango_trimestre(2026, 4) == (dt.date(2026, 10, 1), dt.date(2027, 1, 1))
    assert K.plazo(2026, 4) == dt.date(2027, 1, 30)
    assert K.plazo_efectivo(2026, 4) == dt.date(2027, 2, 1)            # 30/1/2027 es sábado → lunes
    assert K.plazo_efectivo(2026, 1) == dt.date(2026, 4, 20)           # lunes
    p = K.proximo_plazo(dt.date(2026, 11, 8))
    assert (p["anio"], p["t"], p["dias"]) == (2026, 4, 85)              # 22 + 31 + 31 + 1
    assert K.proximo_plazo(dt.date(2027, 1, 25))["t"] == 4
    assert K.proximo_plazo(dt.date(2026, 4, 21))["t"] == 2
