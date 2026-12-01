"""Pruebas de segundea.acciones.aplicar_accion (sin compras reales ni mensajes)."""
import sys
import types

import pytest

from segundea.db import conn
from test_oportunidades import PRECIOS, base, mercado_falso, ref  # noqa: F401  (fixtures compartidas)


@pytest.fixture
def opo(base):  # noqa: F811
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("acc", 200)
    assert puntuar(aid)
    return aid


@pytest.fixture
def sin_negociador(monkeypatch):
    monkeypatch.setitem(sys.modules, "segundea.negociador", None)   # import → ImportError


def _estado(aid):
    with conn() as c:
        return c.execute("select estado, apertura from oportunidades where anuncio_id=%s", (aid,)).fetchone()


def test_accion_desconocida(opo):
    from segundea.acciones import aplicar_accion
    assert aplicar_accion(opo, "robar")["ok"] is False
    assert aplicar_accion("prueba:no_existe", "comprar")["ok"] is False


def test_vista(opo):
    from segundea.acciones import aplicar_accion
    r = aplicar_accion(opo, "vista")
    assert r["ok"] and r["estado"] == "vista" and _estado(opo)["estado"] == "vista"


def test_comprar_crea_stock(opo):
    from segundea.acciones import aplicar_accion
    r = aplicar_accion(opo, "comprar", origen="telegram")
    assert r["ok"] and r["estado"] == "aprobada" and r["stock_id"]
    with conn() as c:
        s = c.execute("select * from stock where id=%s", (r["stock_id"],)).fetchone()
        o = c.execute("select desglose from oportunidades where anuncio_id=%s", (opo,)).fetchone()
    assert s["estado"] == "en_camino" and float(s["precio_compra"]) == 200 and float(s["coste_envio"]) == 0
    assert float(s["beneficio_estimado"]) > 30
    assert o["desglose"]["acciones"][-1]["origen"] == "telegram"
    # repetir no duplica
    assert aplicar_accion(opo, "comprar")["stock_id"] == r["stock_id"]
    # ya aprobada: no se puede descartar desde aquí
    assert aplicar_accion(opo, "descartar")["ok"] is False


def test_comprar_a_precio_negociado_y_aviso_maximo(opo):
    from segundea.acciones import aplicar_accion
    r = aplicar_accion(opo, "comprar", precio=170)
    with conn() as c:
        s = c.execute("select * from stock where id=%s", (r["stock_id"],)).fetchone()
    assert float(s["precio_compra"]) == 170 and "avisos" not in r


def test_comprar_respeta_tope_y_gasto_dia(base, opo):  # noqa: F811
    from segundea.acciones import aplicar_accion
    assert aplicar_accion(opo, "comprar", precio=401)["ok"] is False          # tope_articulo 400
    with conn() as c:
        previo = c.execute("select valor from ajustes where clave='gasto_max_dia'").fetchone()["valor"]
        c.execute("update ajustes set valor='150' where clave='gasto_max_dia'")
    try:
        r = aplicar_accion(opo, "comprar")
        assert r["ok"] is False and "gasto máximo" in r["error"]
        assert _estado(opo)["estado"] == "nueva"
    finally:
        with conn() as c:
            c.execute("update ajustes set valor=%s::jsonb where clave='gasto_max_dia'", (str(previo),))


def test_negociar_sin_negociador(opo, sin_negociador):
    from segundea.acciones import aplicar_accion
    r = aplicar_accion(opo, "negociar")
    assert r["ok"] and r["estado"] == "negociando" and r["negociacion_id"] is None and "aviso" in r
    assert _estado(opo)["estado"] == "negociando"


def test_ofertar_con_negociador_falso(opo, monkeypatch):
    from segundea.acciones import aplicar_accion
    llamadas = []

    def preparar(anuncio_id):
        llamadas.append(anuncio_id)
        with conn() as c:
            o = c.execute("select apertura, maximo from oportunidades where anuncio_id=%s", (anuncio_id,)).fetchone()
            return c.execute("""insert into negociaciones (anuncio_id, apertura, maximo) values (%s,%s,%s)
                                returning id""", (anuncio_id, o["apertura"], o["maximo"])).fetchone()["id"]
    monkeypatch.setitem(sys.modules, "segundea.negociador", types.SimpleNamespace(preparar=preparar))
    assert aplicar_accion(opo, "ofertar")["ok"] is False                      # falta precio
    r = aplicar_accion(opo, "ofertar", precio=165)
    assert r["ok"] and r["negociacion_id"] and llamadas == [opo]
    assert float(_estado(opo)["apertura"]) == 165
    # segunda vez: reutiliza la negociación abierta y actualiza su apertura
    r2 = aplicar_accion(opo, "ofertar", precio=170)
    assert r2["negociacion_id"] == r["negociacion_id"] and llamadas == [opo]
    # descartar cancela la negociación
    assert aplicar_accion(opo, "descartar")["estado"] == "descartada"
    with conn() as c:
        assert c.execute("select estado from negociaciones where id=%s",
                         (r["negociacion_id"],)).fetchone()["estado"] == "cancelada"
    assert aplicar_accion(opo, "comprar")["ok"] is False                      # descartada


def test_comprar_anuncio_no_puntuado(base):  # noqa: F811
    from segundea.acciones import aplicar_accion
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("sin_puntuar", 200)
    r = aplicar_accion(aid, "comprar")
    assert r["ok"] and r["stock_id"]
    aid2 = base.anuncio("malo", 310)
    assert aplicar_accion(aid2, "comprar")["ok"] is False


def test_negociar_usa_la_apertura_de_oportunidades(base):  # noqa: F811
    """El negociador real no calcula su propia apertura: toma la de oportunidades (puntúa si hace falta)."""
    from segundea.acciones import aplicar_accion
    from segundea.negociador import estrategia
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("neg_real", 220)
    r = aplicar_accion(aid, "negociar")
    assert r["ok"] and r["negociacion_id"]
    with conn() as c:
        o = c.execute("select apertura, maximo from oportunidades where anuncio_id=%s", (aid,)).fetchone()
        n = c.execute("select apertura, maximo from negociaciones where id=%s", (r["negociacion_id"],)).fetchone()
    a, m = estrategia.limites(float(o["apertura"]), float(o["maximo"]), 220, 400)
    assert float(n["apertura"]) == a and float(n["maximo"]) == m
    assert 220 * 0.85 <= float(n["apertura"]) <= 220 * 0.92


def test_preparar_sin_oportunidad_puntua_antes(base):  # noqa: F811
    from segundea.negociador import preparar
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("neg_sin_op", 220)
    nid = preparar(aid)
    with conn() as c:
        o = c.execute("select apertura from oportunidades where anuncio_id=%s", (aid,)).fetchone()
        n = c.execute("select apertura from negociaciones where id=%s", (nid,)).fetchone()
    assert o is not None and float(n["apertura"]) == float(o["apertura"])


def test_precio_minimo_venta(base):  # noqa: F811
    from segundea.acciones import aplicar_accion
    from segundea.oportunidades import precio_minimo_venta
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("minimo", 200)
    r = aplicar_accion(aid, "comprar")
    p = precio_minimo_venta(r["stock_id"])
    neto = lambda x: x - 200 - 21 / 121 * (x - 200)  # noqa: E731   (en mano: sin envío ni arreglo)
    assert neto(p) >= 30 and neto(p - 1) < 30                      # neto_min de consolas
    with pytest.raises(ValueError):
        precio_minimo_venta(99999999)
