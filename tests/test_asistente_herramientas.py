"""Pruebas de las herramientas del asistente contra la base `segundea_asistente` (datos sintéticos).

Los módulos de otros agentes (normalizar, mercado, oportunidades, tareas) se sustituyen por stubs
que siguen las firmas de CONTRATO.md.
"""
import datetime as dt
import json
import sys
import types

import pytest
from psycopg.types.json import Jsonb

from segundea.asistente import herramientas as h
from segundea.db import conn

PREFIJO = "test-asis|"


def _limpiar(c):
    c.execute("delete from stock where titulo like 'TEST-ASIS%%'")
    c.execute("delete from oportunidades where anuncio_id like 'testasis:%%'")
    c.execute("delete from ventas where anuncio_id like 'testasis:%%'")
    c.execute("delete from anuncios where id like 'testasis:%%'")
    c.execute("delete from precios where ficha_id in (select id from fichas where clave like %s)", (PREFIJO + "%",))
    c.execute("delete from fichas where clave like %s", (PREFIJO + "%",))


@pytest.fixture(scope="module")
def datos():
    hoy = dt.date.today()
    ahora = dt.datetime.now(dt.timezone.utc)
    with conn() as c:
        _limpiar(c)
        ps5 = c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre)
                           values (%s, 'consolas', 'sony', 'ps5', 'digital', 'PS5 Digital') returning id""",
                        (PREFIJO + "consolas|sony|ps5|digital",)).fetchone()["id"]
        iph = c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre)
                           values (%s, 'moviles', 'apple', 'iphone-13', '128gb', 'iPhone 13 128GB') returning id""",
                        (PREFIJO + "moviles|apple|iphone-13|128gb",)).fetchone()["id"]
        for i in range(40):
            c.execute("""insert into precios (ficha_id, grado, fecha, mediana, p40, rapido, maximo, n_comparables,
                                              ventas_mes, dias_mediana, activos, tendencia, confianza)
                         values (%s, 'B', %s, %s, %s, 290, 345, 22, 21.4, 6, 30, -0.02, 'alta')""",
                      (ps5, hoy - dt.timedelta(days=39 - i), 300 + i * 0.4, 295 + i * 0.4))
        c.execute("""insert into precios (ficha_id, grado, fecha, mediana, n_comparables, ventas_mes, confianza)
                     values (%s, 'B', %s, 380, 3, 1.5, 'baja')""", (iph, hoy))
        for i in range(6):
            aid = f"testasis:v{i}"
            c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, precio_inicial,
                                               ficha_id, grado, estado, fin_en)
                         values (%s, 'wallapop', %s, 'consolas', 'PS5 digital', %s, %s, %s, 'B', 'vendido', %s)""",
                      (aid, f"v{i}", 300 + i, 310 + i, ps5, ahora - dt.timedelta(days=30 * i)))
            c.execute("""insert into ventas (anuncio_id, ficha_id, grado, precio, peso, motivo, dias, fecha)
                         values (%s, %s, 'B', %s, 0.9, 'vendido', 5, %s)""",
                      (aid, ps5, 300 + i, ahora - dt.timedelta(days=30 * i)))
        # oportunidades: una cerca (Barcelona) con envío y otra lejos sin envío
        for aid, precio, ben, lat, envio, riesgo in [("testasis:o1", 220, 55, 41.40, True, "bajo"),
                                                     ("testasis:o2", 250, 25, 40.41, False, "medio")]:
            c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, precio_inicial,
                                               ficha_id, grado, estado, lat, lon, envio, publicado_en)
                         values (%s, 'wallapop', %s, 'consolas', 'PS5 digital 2 mandos', %s, %s, %s, 'B', 'activo',
                                 %s, 2.17, %s, now())""", (aid, aid, precio, precio, ps5, lat, envio))
            c.execute("""insert into oportunidades (anuncio_id, via, precio_compra, precio_venta, costes, beneficio,
                                                    rentabilidad, riesgo, nota, apertura, maximo, desglose)
                         values (%s, 'A', %s, 305, 30, %s, %s, %s, %s, %s, %s, %s)""",
                      (aid, precio, ben, ben / precio, riesgo, 50 + ben, precio - 20, precio + 10,
                       Jsonb({"precio_ref": {"confianza": "alta", "n_comparables": 22}})))
        c.execute("""insert into stock (ficha_id, titulo, grado, estado, comprado_en, precio_compra, coste_envio,
                                        beneficio_estimado, vendido_en, precio_venta)
                     values (%s, 'TEST-ASIS PS5 vendida', 'B', 'vendido', now() - interval '3 days', 200, 7, 60, now(), 300)""",
                  (ps5,))
        c.execute("""insert into stock (ficha_id, titulo, grado, estado, precio_compra, coste_envio, beneficio_estimado)
                     values (%s, 'TEST-ASIS PS5 en casa', 'B', 'en_casa', 210, 7, 50)""", (ps5,))
    yield {"ps5": ps5, "iphone": iph}
    with conn() as c:
        _limpiar(c)


@pytest.fixture
def stubs(monkeypatch, datos):
    """Módulos de otros agentes, con las firmas del contrato."""
    def identificar(texto, nicho=None):
        t = texto.lower()
        if "ps5" in t:
            problemas = ["no_enciende"] if "no enciende" in t else []
            return {"ficha_id": datos["ps5"], "clave": "x", "nombre": "PS5 Digital", "nicho": "consolas",
                    "grado": "B", "extras": {"mandos": 2}, "problemas": problemas, "conf": 0.9}
        if "iphone" in t:
            return {"ficha_id": datos["iphone"], "nombre": "iPhone 13 128GB", "nicho": "moviles",
                    "grado": None, "extras": {}, "problemas": [], "conf": 0.8}
        return {"ficha_id": None, "clave": None, "nombre": None, "nicho": None, "grado": None,
                "extras": {}, "problemas": [], "conf": 0.1}

    def estimar(ficha_id, grado, extras=None):
        n = 22 if ficha_id == datos["ps5"] else 3
        return {"precio": 315, "rango": [290, 345], "rapido": 290, "maximo": 345,
                "confianza": "alta" if n >= 5 else "baja", "n_comparables": n, "ventas_mes": 21.4,
                "dias_mediana": 6, "tendencia": -0.02, "curva": [{"precio": p, "dias": 3} for p in range(250, 350, 5)],
                "ajustes_aplicados": {}, "comparables": [f"wallapop:{i}" for i in range(n)]}

    def simular(precio_compra, ficha_id, grado, extras=None, arreglo_id=None, nicho=None):
        ben = 300 - precio_compra - 20
        return {"A": {"precio_venta": 300, "compra": precio_compra, "beneficio": ben,
                      "rentabilidad": ben / precio_compra, "dias_venta": 6},
                "elegida": "A", "precio_ref": estimar(ficha_id, grado, extras)}

    class LimiteSuperado(Exception):
        def __init__(self, reintentar_en_seg):
            super().__init__("límite")
            self.reintentar_en_seg = reintentar_en_seg

    llamadas = []

    def crear_tarea(tipo, params):
        llamadas.append((tipo, params))
        if params.get("nicho") == "lego":
            raise LimiteSuperado(120)
        return 77

    for nombre, attrs in [("normalizar", {"identificar": identificar}), ("mercado", {"estimar": estimar}),
                          ("oportunidades", {"simular": simular}),
                          ("tareas", {"crear_tarea": crear_tarea, "LimiteSuperado": LimiteSuperado})]:
        m = types.ModuleType(f"segundea.{nombre}")
        for k, v in attrs.items():
            setattr(m, k, v)
        monkeypatch.setitem(sys.modules, f"segundea.{nombre}", m)
    return llamadas


def _ej(nombre, entrada):
    salida, es_error = h.ejecutar(nombre, entrada)
    return json.loads(salida), es_error


# ───────── definiciones ─────────

def test_definiciones_fijas_y_eager():
    assert [t["name"] for t in h.HERRAMIENTAS] == list(h.FUNCIONES)
    for t in h.HERRAMIENTAS:
        assert t["eager_input_streaming"] is True
        assert t["input_schema"]["additionalProperties"] is False
    # serialización determinista (prefijo cacheado)
    assert json.dumps(h.HERRAMIENTAS) == json.dumps(h.HERRAMIENTAS)


def test_validacion_rechaza_entradas_malas():
    r, err = _ej("ver_mercado", {})
    assert err and "falta 'ficha_id'" in r["error"]
    r, err = _ej("ver_mercado", {"ficha_id": "12"})
    assert err and "integer" in r["error"]
    r, err = _ej("simular_compra", {"precio_compra": 100, "ficha_id": 1, "grado": "Z"})
    assert err and "grado" in r["error"]
    r, err = _ej("buscar_fichas", {"q": "ps5", "inventado": 1})
    assert err and "desconocido" in r["error"]
    r, err = _ej("no_existe", {})
    assert err
    r, err = _ej("mi_stock", "no es un objeto")
    assert err


def test_modulo_ausente_da_error_claro(datos, monkeypatch):
    # simula que el módulo no existe (ya está integrado, así que se fuerza el ImportError)
    monkeypatch.setitem(sys.modules, "segundea.normalizar", None)
    r, err = _ej("estimar_precio", {"texto": "ps5 digital"})
    assert err and "segundea.normalizar aún no está disponible" in r["error"]


# ───────── consultas en vivo ─────────

def test_buscar_fichas(datos):
    r, err = _ej("buscar_fichas", {"q": "ps5"})
    assert not err
    ids = [i["id"] for i in r["items"]]
    assert datos["ps5"] in ids
    item = next(i for i in r["items"] if i["id"] == datos["ps5"])
    assert item["grados"]["B"]["confianza"] == "alta"
    assert item["grados"]["B"]["n_comparables"] == 22
    r, _ = _ej("buscar_fichas", {"q": "iphone 13", "nicho": "moviles"})
    assert [i["id"] for i in r["items"]] == [datos["iphone"]]


def test_ver_mercado(datos):
    r, err = _ej("ver_mercado", {"ficha_id": datos["ps5"], "dias": 30})
    assert not err
    assert r["ultimo"]["B"]["precio"] == pytest.approx(315.6)
    assert 1 <= len(r["serie"]["B"]) <= 16
    assert sum(m["ventas"] for m in r["temporada"]) == pytest.approx(5.4)
    r, err = _ej("ver_mercado", {"ficha_id": 99999999})
    assert err and "no existe" in r["error"]


def test_buscar_oportunidades_filtros(datos):
    r, _ = _ej("buscar_oportunidades", {"nicho": "consolas"})
    ids = [i["anuncio_id"] for i in r["items"]]
    assert ids[:2] == ["testasis:o1", "testasis:o2"]          # orden por nota
    r, _ = _ej("buscar_oportunidades", {"min_beneficio": 40})
    assert [i["anuncio_id"] for i in r["items"]] == ["testasis:o1"]
    r, _ = _ej("buscar_oportunidades", {"mano": True})
    assert "testasis:o2" not in [i["anuncio_id"] for i in r["items"]]   # Madrid, fuera del radio
    r, _ = _ej("buscar_oportunidades", {"envio": False, "riesgo": ["medio"]})
    assert [i["anuncio_id"] for i in r["items"]] == ["testasis:o2"]
    assert r["items"][0]["n_comparables"] == 22


def test_mi_stock_y_cuentas(datos):
    r, _ = _ej("mi_stock", {})
    titulos = [i["titulo"] for i in r["items"]]
    assert "TEST-ASIS PS5 en casa" in titulos and "TEST-ASIS PS5 vendida" not in titulos
    assert r["capital_en_stock"] >= 217
    r, _ = _ej("mi_stock", {"estado": "vendido"})
    assert [i["titulo"] for i in r["items"]] == ["TEST-ASIS PS5 vendida"]
    r, err = _ej("mis_cuentas", {})
    assert not err
    assert r["vendidos"] >= 1
    # 300 − 200 − 7 − IVA REBU (21/121 × 100 = 17,36) = 75,64
    assert r["beneficio"] == pytest.approx(75.64, abs=0.01)
    assert r["por_nicho"][0]["nicho"] == "consolas"
    assert "oportunidades_abiertas" in r["hoy"]
    r, err = _ej("mis_cuentas", {"mes": "noviembre"})
    assert err


def test_ver_ajustes(datos):
    r, _ = _ej("ver_ajustes", {})
    assert r["ajustes"]["beneficio_min"] == 30
    assert "ia_activa" not in r["ajustes"]
    assert len(r["arreglos"]) >= 1


# ───────── con los módulos de otros agentes (stubs) ─────────

def test_estimar_precio_por_texto(stubs, datos):
    r, err = _ej("estimar_precio", {"texto": "ps5 digital con 2 mandos"})
    assert not err
    assert r["ficha"]["id"] == datos["ps5"] and r["grado"] == "B"
    assert r["estimacion"]["n_comparables"] == 22
    assert len(r["estimacion"]["comparables"]) == 6          # recortado: 5 + «y N más»
    assert len(r["estimacion"]["curva"]) <= 10
    assert r["veredicto"]["recomendable"] is None              # sin precio de compra no hay recomendación


def test_estimar_precio_no_reconocido(stubs):
    r, _ = _ej("estimar_precio", {"texto": "cafetera rara"})
    assert "No reconozco" in r["error"] and "candidatas" in r


def test_estimar_precio_confianza_baja(stubs, datos):
    r, _ = _ej("estimar_precio", {"texto": "iphone 13"})
    assert r["notas"] == ["grado no indicado: supongo B (buen estado)"]
    assert r["veredicto"]["recomendable"] is False
    assert "confianza baja" in r["veredicto"]["motivos"][0]


def test_simular_compra_veredicto(stubs, datos):
    r, _ = _ej("simular_compra", {"precio_compra": 200, "ficha_id": datos["ps5"], "grado": "B"})
    assert r["desglose"]["A"]["beneficio"] == 80
    assert r["veredicto"]["recomendable"] is True
    r, _ = _ej("simular_compra", {"precio_compra": 270, "ficha_id": datos["ps5"], "grado": "B"})
    assert r["veredicto"]["recomendable"] is False
    assert any("beneficio" in m for m in r["veredicto"]["motivos"])
    r, _ = _ej("simular_compra", {"precio_compra": 200, "ficha_id": datos["iphone"], "grado": "B"})
    assert r["veredicto"]["recomendable"] is False         # 3 comparables


def test_tasar_foto(stubs, datos):
    r, _ = _ej("tasar_foto", {"descripcion": "PS5 digital blanca", "grado": "C", "extras": {"caja": True},
                              "precio_ofrecido": 180})
    assert r["grado"] == "C" and r["extras"] == {"mandos": 2, "caja": True}
    assert r["simulacion"]["A"]["beneficio"] == 100
    assert r["veredicto"]["recomendable"] is True
    r, _ = _ej("tasar_foto", {"descripcion": "PS5 digital", "problemas": ["pantalla_rota"], "precio_ofrecido": 100})
    assert r["veredicto"]["recomendable"] is False
    assert "pantalla_rota" in r["veredicto"]["motivos"][0]


def test_pedir_actualizacion(stubs, datos):
    r, err = _ej("pedir_actualizacion", {"tipo": "ficha", "id": str(datos["ps5"])})
    assert not err and r["tarea_id"] == 77
    assert stubs[-1] == ("actualizar_ficha", {"ficha_id": datos["ps5"]})
    r, err = _ej("pedir_actualizacion", {"tipo": "nicho", "id": "lego"})
    assert err and r["reintentar_en_seg"] == 120
    r, err = _ej("pedir_actualizacion", {"tipo": "nicho", "id": "coches"})
    assert err and "nicho desconocido" in r["error"]
