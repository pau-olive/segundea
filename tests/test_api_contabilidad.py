"""Contabilidad contra la base (segundea_api_test) y la API: escenario de 2031 con las cifras hechas a mano
(ver tests/test_contabilidad.py). Solo toca sus filas: stock y gastos cuyo título/concepto empieza por «CONTA »
y años 2031-2032, que no usa nadie más."""
import base64
import datetime as dt
import io
import json
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from segundea import config
from segundea.db import conn

TOKEN = "token-conta-789"
H = {"Authorization": f"Bearer {TOKEN}"}
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
B64 = base64.b64encode(PDF).decode()
S: dict = {}


def _ts(fecha: str) -> str:
    return f"{fecha} 12:00:00+01"


def _limpiar():
    with conn() as c:
        c.execute("delete from gastos where concepto like 'CONTA %%'")
        ids = [r["id"] for r in c.execute("select id from stock where titulo like 'CONTA %%'").fetchall()]
        propias = [f"propia:{i}" for i in ids]          # ventas propias que sincroniza el mercado al vender
        c.execute("delete from ventas where anuncio_id = any(%s)", (propias,))
        c.execute("delete from historial where anuncio_id = any(%s)", (propias,))
        c.execute("delete from anuncios where id = any(%s)", (propias,))
        c.execute("delete from stock where id = any(%s)", (ids,))


def _stock(c, clave, compra, comprado, envio=0, arreglo=0, vendido=None, venta=None, estado=None,
           plataforma_venta=None, plataformas=None):
    estado = estado or ("vendido" if vendido else "en_casa")
    S[clave] = c.execute("""insert into stock (titulo, estado, comprado_en, precio_compra, coste_envio, coste_arreglo,
                              vendido_en, precio_venta, plataforma_venta, plataformas)
                            values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) returning id""",
                         (f"CONTA {clave}", estado, _ts(comprado), compra, envio, arreglo,
                          _ts(vendido) if vendido else None, venta, plataforma_venta,
                          json.dumps(plataformas or []))).fetchone()["id"]


def _gasto(c, concepto, fecha, importe, iva=0, deducible=True, categoria="otros"):
    c.execute("""insert into gastos (fecha, concepto, categoria, importe, iva_soportado, deducible)
                 values (%s,%s,%s,%s,%s,%s)""", (fecha, f"CONTA {concepto}", categoria, importe, iva, deducible))


WALLA = [{"plataforma": "wallapop", "url": "https://es.wallapop.com/item/x", "precio": 1}]


@pytest.fixture(scope="module", autouse=True)
def base():
    nombre = config.DATABASE_URL.rsplit("/", 1)[-1]
    if not nombre.startswith("segundea_api"):
        pytest.exit(f"solo contra segundea_api*, no contra «{nombre}»")
    from segundea import migrar
    migrar.main([])
    _limpiar()
    with conn() as c:
        _stock(c, "S1", 200, "2031-01-10", envio=7, arreglo=8, vendido="2031-02-15", venta=300,
               plataforma_venta="wallapop")
        _stock(c, "S2", 250, "2031-03-20", vendido="2031-05-10", venta=400, plataformas=WALLA)
        _stock(c, "S3", 300, "2031-07-01", vendido="2031-08-01", venta=500, plataformas=WALLA)
        _stock(c, "S4", 250, "2031-07-05", envio=7, vendido="2031-09-01", venta=240, plataforma_venta="en_mano",
               plataformas=WALLA)
        _stock(c, "S5", 180, "2031-08-20")                                  # sin vender: existencias
        _stock(c, "S6", 100, "2031-02-01", estado="devuelto")              # devuelto: no cuenta
        _gasto(c, "herramienta", "2031-03-01", 121, 21, categoria="herramientas")
        _gasto(c, "cena", "2031-03-05", 50, 0, deducible=False)
        _gasto(c, "cuota", "2031-04-15", 80, 0, categoria="cuota_autonomo")
        # DAC7 2032: vinted 24 ventas de 60 € (80 % de 30 ventas) · wallapop 1.000 + 999,99 (casi 2.000 €)
        for i in range(24):
            _stock(c, f"V{i}", 30, "2032-01-02", vendido="2032-02-01", venta=60, plataforma_venta="vinted")
        _stock(c, "W1", 500, "2032-01-02", vendido="2032-03-01", venta=1000, plataforma_venta="wallapop")
        _stock(c, "W2", 500, "2032-01-02", vendido="2032-03-02", venta=D("999.99"), plataforma_venta="wallapop")
    yield
    _limpiar()


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    monkeypatch.setenv("SEGUNDEA_JUSTIFICANTES", str(tmp_path / "justificantes"))
    from segundea.api.app import crear_app
    with TestClient(crear_app()) as c:
        c.dir = tmp_path / "justificantes"
        yield c


def _q(cliente, t):
    r = cliente.get(f"/api/contabilidad/trimestre?anio=2031&t={t}", headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def test_trimestre_1(cliente):
    q = _q(cliente, 1)
    assert q["ingresos"] == 300 and q["ingresos_sin_iva"] == 285.25
    assert q["compras"] == 465 and q["consumo_existencias"] == 215        # S1 215 + S2 250; vendido solo S1
    assert q["gastos"] == 171 and q["gastos_deducibles_sin_iva"] == 100  # la cena no es deducible
    assert q["margen_rebu"] == 85 and q["iva_rebu"] == 14.75 and q["iva_soportado"] == 21
    assert q["m303"]["resultado"] == -6.25 and q["m303"]["tipo"] == "a_compensar"
    assert q["m130"]["rendimiento_acumulado"] == -29.75 and q["m130"]["pago"] == 0
    assert q["existencias_cierre"] == 250                                 # S2 aún sin vender
    assert q["plazo"] == "2031-04-20" and q["plazo_efectivo"] == "2031-04-21"   # 20/4/2031 es domingo
    assert [o["stock_id"] for o in q["operaciones"]] == [S["S1"]]
    o = q["operaciones"][0]
    assert (o["margen"], o["iva"], o["base_rebu"], o["costes_directos"]) == (85, 14.75, 70.25, 15)


def test_trimestres_2_3_4_y_130_acumulado(cliente):
    q2, q3, q4 = _q(cliente, 2), _q(cliente, 3), _q(cliente, 4)
    assert q2["iva_rebu"] == 26.03 and q2["m303"]["resultado"] == 26.03 and q2["consumo_existencias"] == 250
    assert q2["m130"]["rendimiento_acumulado"] == 14.22 and q2["m130"]["pago"] == 2.84
    assert q3["margen_rebu"] == 200 and q3["margen_negativo"] == -17 and q3["iva_rebu"] == 34.71
    assert q3["consumo_existencias"] == 557 and q3["existencias_cierre"] == 180
    assert q3["m130"]["rendimiento_acumulado"] == 162.51 and q3["m130"]["pagos_anteriores"] == 2.84
    assert q3["m130"]["pago"] == 29.66
    assert q4["m130"]["pago"] == 0 and q4["plazo"] == "2032-01-30" and q4["plazo_efectivo"] == "2032-01-30"


def test_modulo_trimestre_igual_que_la_api(cliente):
    """segundea.contabilidad.trimestre() (lo usan los avisos) = lo que devuelve la API."""
    from segundea.api.comun import RespuestaJSON
    from segundea.contabilidad import trimestre
    t = trimestre(2031, 3)
    assert t["m130"]["pago"] == D("29.66") and isinstance(t["iva_rebu"], D)
    assert json.loads(RespuestaJSON(t).body) == _q(cliente, 3)


def test_anio_y_dac7(cliente):
    a = cliente.get("/api/contabilidad/anio?anio=2031", headers=H).json()
    assert [t["t"] for t in a["trimestres"]] == [1, 2, 3, 4] and "operaciones" not in a["trimestres"][0]
    assert a["total"]["iva_rebu"] == 75.49 and a["total"]["m130_pagos"] == 32.5 and a["total"]["n_ventas"] == 4
    # S2 y S3 sin plataforma guardada → la última publicada (wallapop); S4 en mano no cuenta
    assert a["dac7"] == [{**a["dac7"][0], "plataforma": "wallapop", "ventas": 3, "importe": 1200,
                          "estado": "lejos", "aviso": False}]
    d = {x["plataforma"]: x for x in cliente.get("/api/contabilidad/anio?anio=2032", headers=H).json()["dac7"]}
    assert d["vinted"]["ventas"] == 24 and d["vinted"]["importe"] == 1440 and d["vinted"]["estado"] == "cerca"
    assert d["wallapop"]["importe"] == 1999.99 and d["wallapop"]["estado"] == "cerca"
    from segundea.contabilidad import dac7
    with conn() as c:
        c.execute("""insert into stock (titulo, estado, comprado_en, precio_compra, vendido_en, precio_venta,
                       plataforma_venta) values ('CONTA W3','vendido','2032-01-02',0.01,'2032-03-03 12:00+01',0.01,
                       'wallapop')""")
    w = next(x for x in dac7(2032) if x["plataforma"] == "wallapop")
    assert w["importe"] == D("2000.00") and w["estado"] == "supera"


def test_libro(cliente):
    r = cliente.get("/api/contabilidad/libro?desde=2031-01-01&hasta=2031-03-31", headers=H).json()
    tipos = [(i["tipo"], i["concepto"]) for i in r["items"]]
    assert ("ingreso", "Venta: CONTA S1") in tipos and ("gasto", "Compra: CONTA S6") not in tipos
    venta = next(i for i in r["items"] if i["tipo"] == "ingreso")
    assert (venta["importe"], venta["iva"], venta["base"], venta["stock_id"]) == (300, 14.75, 285.25, S["S1"])
    herr = next(i for i in r["items"] if i["concepto"] == "CONTA herramienta")
    assert (herr["importe"], herr["iva"], herr["base"], herr["categoria"]) == (121, 21, 100, "herramientas")
    t = r["totales"]
    # gastos: compras 215 + 250, herramienta 121, cena 50 = 636 ; bases 615 ; caja 285,25 − 615
    assert (t["ingresos"], t["gastos"], t["iva_soportado"], t["base_gastos"]) == (300, 636, 21, 615)
    assert t["resultado_caja"] == -329.75
    assert [i["tipo"] for i in cliente.get("/api/contabilidad/libro?desde=2031-01-01&hasta=2031-03-31&tipo=ingreso",
                                            headers=H).json()["items"]] == ["ingreso"]
    assert cliente.get("/api/contabilidad/libro?desde=2031-05-01&hasta=2031-01-01", headers=H).status_code == 422
    assert cliente.get("/api/contabilidad/libro?tipo=otro", headers=H).status_code == 422
    assert cliente.get("/api/contabilidad/libro").status_code == 401


def test_gastos_crud_y_justificante(cliente):
    r = cliente.post("/api/contabilidad/gastos", headers=H, json={
        "fecha": "2031-06-10", "concepto": "CONTA cajas", "categoria": "material", "importe": 24.2,
        "iva_soportado": 4.2, "proveedor": "Cajas SL", "justificante_base64": B64, "nombre_fichero": "Tíquet cajas.pdf"})
    assert r.status_code == 201, r.text
    g = r.json()
    assert g["base"] == 20 and g["justificante"].startswith("2031/06/gasto-") and g["justificante"].endswith(".pdf")
    f = cliente.get(g["justificante_url"], headers=H)
    assert f.status_code == 200 and f.content == PDF and f.headers["content-type"] == "application/pdf"
    assert cliente.get(g["justificante_url"]).status_code == 401
    viejo = cliente.dir / g["justificante"]
    assert viejo.is_file()
    # cambiar importe y justificante: el fichero viejo se borra
    g2 = cliente.patch(f"/api/contabilidad/gastos/{g['id']}", headers=H, json={
        "importe": 30.25, "iva_soportado": 5.25, "justificante_base64": B64, "nombre_fichero": "nuevo.pdf"}).json()
    assert g2["base"] == 25 and g2["justificante"] != g["justificante"] and not viejo.exists()
    lista = cliente.get("/api/contabilidad/gastos?desde=2031-06-01&hasta=2031-06-30", headers=H).json()["items"]
    assert [x["id"] for x in lista] == [g["id"]]
    assert cliente.get("/api/contabilidad/gastos?categoria=material&desde=2031-01-01", headers=H).json()["items"]
    r = cliente.delete(f"/api/contabilidad/gastos/{g['id']}", headers=H)
    assert r.json() == {"ok": True, "id": g["id"]} and not (cliente.dir / g2["justificante"]).exists()
    assert cliente.delete(f"/api/contabilidad/gastos/{g['id']}", headers=H).status_code == 404


@pytest.mark.parametrize("cuerpo,texto", [
    ({"importe": 10, "iva_soportado": 20}, "IVA"),
    ({"importe": 10, "justificante_base64": B64}, "nombre_fichero"),
    ({"importe": 10, "justificante_base64": B64, "nombre_fichero": "a.exe"}, "no admitido"),
    ({"importe": 10, "justificante_base64": B64, "nombre_fichero": "a.png"}, "PNG"),
    ({"importe": 10, "justificante_base64": "%%%no-base64", "nombre_fichero": "a.pdf"}, "base64"),
    ({"importe": 10, "stock_id": 999999}, "stock"),
    ({"importe": -1}, "importe"),
    ({"importe": 10, "categoria": "vicios"}, "categoria"),
])
def test_gastos_errores(cliente, cuerpo, texto):
    r = cliente.post("/api/contabilidad/gastos", headers=H, json={"fecha": "2031-06-11", "concepto": "CONTA mal",
                                                                    **cuerpo})
    assert r.status_code == 422 and texto in r.json()["error"], r.text
    assert not list(cliente.dir.rglob("*.pdf")) if cliente.dir.exists() else True


def test_justificante_fuera_de_la_carpeta(cliente, tmp_path):
    (tmp_path / "secreto.pdf").write_bytes(PDF)
    for ruta in ("../secreto.pdf", "..%2Fsecreto.pdf", "2031/06/no-existe.pdf", "%2E%2E/secreto.pdf"):
        assert cliente.get(f"/api/contabilidad/justificante/{ruta}", headers=H).status_code == 404, ruta


def test_factura_de_stock(cliente):
    r = cliente.post(f"/api/contabilidad/stock/{S['S1']}/factura", headers=H,
                     json={"tipo": "venta", "justificante_base64": B64, "nombre_fichero": "factura.pdf"})
    d = r.json()
    assert r.status_code == 200 and d["factura_venta"].startswith("2031/02/venta-")
    assert cliente.get(d["url"], headers=H).content == PDF
    lib = cliente.get("/api/contabilidad/libro?desde=2031-02-01&hasta=2031-02-28&tipo=ingreso", headers=H).json()
    assert lib["items"][0]["justificante"] == d["factura_venta"]
    assert cliente.post("/api/contabilidad/stock/999999/factura", headers=H,
                        json={"tipo": "compra", "justificante_base64": B64,
                              "nombre_fichero": "f.pdf"}).status_code == 404


def test_exportar_csv(cliente):
    r = cliente.get("/api/contabilidad/exportar?anio=2031&t=1&formato=csv", headers=H)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert "segundea_contabilidad_2031_T1.csv" in r.headers["content-disposition"]
    texto = r.content.decode("utf-8")
    assert texto.startswith("﻿") and "ORIENTATIVA" in texto and "LIBRO DE INGRESOS Y GASTOS" in texto
    assert "Venta: CONTA S1;venta;300,00;14,75;285,25" in texto
    assert "Modelo 303 (orientativo): resultado;-6,25" in texto and "OPERACIONES REBU 2031 T1" in texto


def test_exportar_xlsx(cliente):
    from openpyxl import load_workbook
    r = cliente.get("/api/contabilidad/exportar?anio=2031&formato=xlsx", headers=H)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Libro", "Resumen", "Operaciones REBU"]
    ops = [row for row in wb["Operaciones REBU"].iter_rows(min_row=2, values_only=True)]
    assert sorted(round(o[7], 2) for o in ops) == [0, 14.75, 26.03, 34.71]
    res = {row[0]: row[1:] for row in wb["Resumen"].iter_rows(min_row=3, values_only=True)}
    assert res["Modelo 130 (orientativo): a pagar"] == (0, 2.84, 29.66, 0)
    assert cliente.get("/api/contabilidad/exportar?anio=2031&formato=pdf", headers=H).status_code == 422


def test_vendido_guarda_plataforma(cliente):
    with conn() as c:
        ids = [c.execute("""insert into stock (titulo, estado, precio_compra, plataformas) values (%s,'publicado',50,
                              %s::jsonb) returning id""", (f"CONTA P{i}", json.dumps(WALLA))).fetchone()["id"]
               for i in range(3)]
    cliente.post(f"/api/stock/{ids[0]}/vendido", headers=H, json={"precio": 80})
    cliente.post(f"/api/stock/{ids[1]}/vendido", headers=H, json={"precio": 80, "en_mano": True})
    cliente.post(f"/api/stock/{ids[2]}/vendido", headers=H, json={"precio": 80, "plataforma": "vinted"})
    assert cliente.post(f"/api/stock/{ids[2]}/vendido", headers=H,
                        json={"precio": 80, "plataforma": "Mal Hecho"}).status_code in (409, 422)
    with conn() as c:
        pl = [c.execute("select plataforma_venta from stock where id=%s", (i,)).fetchone()["plataforma_venta"]
              for i in ids]
    assert pl == ["wallapop", "en_mano", "vinted"]
