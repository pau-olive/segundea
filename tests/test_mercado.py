"""Pruebas de segundea.mercado contra la base de desarrollo (DATABASE_URL = segundea_mercado).

Cada prueba crea sus fichas ('prueba|…') y anuncios ('prueba:…') con historiales sintéticos y los
borra al acabar, así no ensucia la muestra real.
"""
import itertools
import json
import random
from datetime import datetime, timedelta, timezone

import pytest

from segundea.db import conn
from segundea.mercado import detectar_ventas, estimar, recalcular
from segundea.mercado import config
from segundea.mercado.ventas import clasificar

AHORA = datetime.now(timezone.utc)
_cont = itertools.count(1)


def hace(dias: float) -> datetime:
    return AHORA - timedelta(days=dias)


# ───────────── utilidades de datos ─────────────

@pytest.fixture
def limpiar():
    yield
    with conn() as c:
        c.execute("delete from ventas where anuncio_id like 'prueba:%' or anuncio_id like 'propia:%'")
        c.execute("delete from stock where titulo like 'PRUEBA %'")
        c.execute("delete from anuncios where id like 'propia:%' and titulo like 'PRUEBA %'")
        c.execute("delete from precios where ficha_id in (select id from fichas where clave like 'prueba|%')")
        c.execute("delete from externos where ficha_id in (select id from fichas where clave like 'prueba|%')")
        c.execute("delete from anuncios where id like 'prueba:%'")
        c.execute("delete from fichas where clave like 'prueba|%'")


def ficha(nombre="PS5 Digital", nicho="consolas") -> int:
    with conn() as c:
        return c.execute("""insert into fichas (clave, nicho, modelo, nombre) values (%s,%s,%s,%s) returning id""",
                         (f"prueba|{nombre.lower()}|{next(_cont)}", nicho, nombre, nombre)).fetchone()["id"]


def anuncio(ficha_id, precio, *, estado="activo", grado="B", publicado=10.0, fin=None, inicial=None,
            eventos=(), extras=None, vendedor=None, titulo=None, problemas=None, republicado_de=None,
            descripcion=None) -> str:
    """Crea un anuncio y su historial. `publicado`/`fin` en días hacia atrás; `eventos` = [(dias_atras, tipo, antes, despues)]."""
    aid = f"prueba:{next(_cont)}"
    pub = hace(publicado)
    fin_en = hace(fin) if fin is not None else None
    with conn() as c:
        c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, precio_inicial, vendedor_id,
                         estado, publicado_en, primera_vez, ultima_vez, fin_en, ficha_id, grado, extras, problemas,
                         republicado_de, normalizado_en, descripcion)
                     values (%s,'wallapop',%s,'consolas',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,now(),%s)""",
                  (aid, aid, titulo or f"PRUEBA {aid}", precio, inicial or precio, vendedor or f"v-{aid}", estado,
                   pub, pub, fin_en or AHORA, fin_en, ficha_id, grado, json.dumps(extras or {}),
                   json.dumps(problemas or []), republicado_de, descripcion))
        c.execute("insert into historial (anuncio_id, en, tipo, despues) values (%s,%s,'alta',%s::jsonb)",
                  (aid, pub, json.dumps({"precio": inicial or precio})))
        for d, tipo, antes, despues in eventos:
            c.execute("insert into historial (anuncio_id, en, tipo, antes, despues) values (%s,%s,%s,%s::jsonb,%s::jsonb)",
                      (aid, hace(d), tipo, json.dumps(antes), json.dumps(despues)))
    return aid


def venta(aid):
    with conn() as c:
        return c.execute("select * from ventas where anuncio_id=%s", (aid,)).fetchone()


# ───────────── clasificar (pura) ─────────────

P = config.PARAMETROS_DEFECTO
PESOS = config.PESOS_DEFECTO


def _a(**kw):
    base = {"estado": "desaparecido", "precio": 300, "precio_inicial": 300, "problemas": [],
            "publicado_en": hace(10), "fin_en": hace(0), "ultima_vez": hace(0)}
    base.update(kw)
    return base


def test_clasificar_casos():
    ctx = {"ref": 300, "dias_rapido": 14}
    assert clasificar(_a(estado="vendido"), [], ctx, P, PESOS) == ("vendido", 1.0)
    assert clasificar(_a(), [{"tipo": "reservado", "en": hace(2)}], ctx, P, PESOS) == ("reservado_desaparecido", 0.9)
    # reservado y luego desreservado no cuenta como reserva
    assert clasificar(_a(publicado_en=hace(30)),
                      [{"tipo": "reservado", "en": hace(5)}, {"tipo": "desreservado", "en": hace(3)}],
                      ctx, P, PESOS)[0] == "desaparecido"
    baja = {"tipo": "precio", "en": hace(3), "antes": {"precio": 330}, "despues": {"precio": 300}}
    assert clasificar(_a(publicado_en=hace(30), precio_inicial=330), [baja], ctx, P, PESOS) == ("bajada_desaparecido", 0.7)
    assert clasificar(_a(publicado_en=hace(4)), [], ctx, P, PESOS) == ("rapido", 0.6)
    assert clasificar(_a(publicado_en=hace(90)), [], ctx, P, PESOS) == ("viejo", 0.3)
    # bajada hace 70 días y luego nada: viejo, no bajada
    baja_vieja = {**baja, "en": hace(70)}
    assert clasificar(_a(publicado_en=hace(100), precio_inicial=330), [baja_vieja], ctx, P, PESOS)[0] == "viejo"
    assert clasificar(_a(estado="republicado"), [], ctx, P, PESOS)[1] == 0
    assert clasificar(_a(), [], {**ctx, "republicado": True}, P, PESOS)[0] == "republicado"
    assert clasificar(_a(precio=20), [], ctx, P, PESOS)[0] == "absurdo"
    assert clasificar(_a(precio=5000), [], ctx, P, PESOS)[0] == "absurdo"
    assert clasificar(_a(), [], {**ctx, "tienda": True}, P, PESOS)[0] == "tienda"
    assert clasificar(_a(problemas=["icloud"]), [], ctx, P, PESOS)[0] == "roto"
    # rápido pero caro (no "a precio normal") ⇒ desaparecido normal
    assert clasificar(_a(publicado_en=hace(4), precio=400), [], ctx, P, PESOS)[0] == "desaparecido"


# ───────────── detectar_ventas ─────────────

def test_detectar_ventas_pesos_e_idempotencia(limpiar):
    f = ficha()
    for i in range(6):     # mercado activo de referencia (≈ 300 €)
        anuncio(f, 295 + i * 3)
    vendido = anuncio(f, 310, estado="vendido", publicado=8, fin=1)
    reservado = anuncio(f, 300, estado="desaparecido", publicado=12, fin=2,
                        eventos=[(4, "reservado", None, None)])
    bajada = anuncio(f, 285, estado="desaparecido", publicado=25, fin=1, inicial=320,
                     eventos=[(5, "precio", {"precio": 320}, {"precio": 285})])
    rapido = anuncio(f, 300, estado="desaparecido", publicado=3, fin=0.5)
    viejo = anuncio(f, 340, estado="desaparecido", publicado=95, fin=1)
    original = anuncio(f, 300, estado="desaparecido", publicado=20, fin=6)
    anuncio(f, 300, publicado=5, republicado_de=original)
    republicado = anuncio(f, 300, estado="republicado", publicado=20, fin=3)
    absurdo = anuncio(f, 15, estado="vendido", publicado=5, fin=1)
    roto = anuncio(f, 120, estado="vendido", publicado=5, fin=1, problemas=["no_enciende"])
    tienda = [anuncio(f, 280, estado="desaparecido", publicado=4, fin=1, vendedor="tienda-1",
                      titulo="PRUEBA PS5 digital nueva precintada") for _ in range(3)]

    n1 = detectar_ventas()
    assert venta(vendido)["motivo"] == "vendido" and float(venta(vendido)["peso"]) == 1.0
    assert venta(reservado)["motivo"] == "reservado_desaparecido"
    assert float(venta(reservado)["peso"]) == 0.9
    assert venta(bajada)["motivo"] == "bajada_desaparecido"
    assert venta(rapido)["motivo"] == "rapido"
    assert venta(viejo)["motivo"] == "viejo" and float(venta(viejo)["peso"]) == 0.3
    for aid in (original, republicado, absurdo, roto, *tienda):
        assert venta(aid) is None, aid
    assert float(venta(vendido)["dias"]) == pytest.approx(7, abs=0.01)

    n2 = detectar_ventas()
    assert n1 == n2      # idempotente

    # el reservado vuelve a aparecer activo ⇒ deja de ser venta
    with conn() as c:
        c.execute("update anuncios set estado='activo', fin_en=null where id=%s", (reservado,))
    detectar_ventas()
    assert venta(reservado) is None


def test_ventas_propias(limpiar):
    f = ficha("Switch OLED")
    with conn() as c:
        sid = c.execute("""insert into stock (ficha_id, titulo, grado, estado, precio_compra, precio_venta,
                                              publicado_en, vendido_en)
                           values (%s,'PRUEBA switch oled','A','vendido',180,245,%s,%s) returning id""",
                        (f, hace(6), hace(1))).fetchone()["id"]
    detectar_ventas()
    v = venta(f"propia:{sid}")
    assert v["propia"] is True and float(v["peso"]) == 1.0 and float(v["precio"]) == 245 and v["grado"] == "A"
    # si el stock deja de estar vendido, sale de ventas
    with conn() as c:
        c.execute("update stock set estado='devuelto' where id=%s", (sid,))
    detectar_ventas()
    assert venta(f"propia:{sid}") is None


# ───────────── recalcular / estimar ─────────────

def _mercado_con_ventas(f, n=20, centro=300, grado="B", semilla=1):
    rnd = random.Random(semilla)
    ids = []
    for i in range(n):
        precio = round(centro * rnd.uniform(0.9, 1.1))
        dias_pub = rnd.uniform(2, 15)
        fin = rnd.uniform(0, 50)
        ids.append(anuncio(f, precio, estado="vendido", grado=grado, publicado=fin + dias_pub, fin=fin,
                           extras={"mandos": 1}))
    return ids


def test_recalcular_con_ventas_alta_confianza_y_atipicos(limpiar):
    f = ficha()
    _mercado_con_ventas(f, 20, 300)
    # atípicos que no llegan a "absurdos": deben salir por MAD
    anuncio(f, 520, estado="vendido", publicado=6, fin=1)
    anuncio(f, 130, estado="vendido", publicado=6, fin=1)
    for i in range(5):
        anuncio(f, 320 + i * 5)                     # activos
    detectar_ventas()
    assert recalcular(f) == 5                       # '*', A, B, C, D
    e = estimar(f, "B")
    assert 285 <= e["precio"] <= 315
    assert e["confianza"] == "alta" and e["n_comparables"] >= 15
    assert e["rango"][0] <= e["precio"] <= e["rango"][1]
    assert e["rapido"] < e["precio"] < e["maximo"]
    assert e["dias_mediana"] is not None and 2 <= e["dias_mediana"] <= 15
    assert e["ventas_mes"] > 5
    assert len(e["curva"]) == 9 and e["curva"][0]["dias"] < e["curva"][-1]["dias"]
    assert all(c.startswith("prueba:") for c in e["comparables"])
    with conn() as c:
        ids_atipicos = [r["id"] for r in c.execute(
            "select id from anuncios where ficha_id=%s and precio in (520,130)", (f,))]
    assert not set(ids_atipicos) & set(e["comparables"])
    # el grado A sin ventas A se deriva de B; sin factor aprendido de ventas, solo media subida (+5 %, no +10 %)
    # y baja la confianza (auditoría: no inflar la A con datos que no son de A)
    a = estimar(f, "A")
    assert a["precio"] == pytest.approx(e["precio"] * 1.05, rel=0.03)
    assert a["confianza"] == "media"
    d = estimar(f, "D")
    assert d["precio"] == pytest.approx(e["precio"] * 0.60, rel=0.03)


def test_extras_suben_el_precio(limpiar):
    f = ficha()
    _mercado_con_ventas(f, 16, 300)
    detectar_ventas()
    recalcular(f)
    normal = estimar(f, "B", {"mandos": 1})
    dos = estimar(f, "B", {"mandos": 2, "caja": True, "juegos": 2})
    assert dos["precio"] > normal["precio"]
    assert "extra:mandos" in dos["ajustes_aplicados"] and dos["ajustes_aplicados"]["extra:mandos"] > 0
    assert normal["ajustes_aplicados"] == {}


def test_pocas_ventas_usa_pedidos_con_descuento(limpiar):
    f = ficha("Xbox Series S")
    anuncio(f, 210, estado="vendido", publicado=6, fin=1)
    for i in range(20):
        anuncio(f, 240 + (i % 5) * 5)               # pedidos ≈ 250
    detectar_ventas()
    recalcular(f)
    e = estimar(f, "B")
    # 250 × 0,88 ≈ 220, mezclado con la venta de 210
    assert 205 <= e["precio"] <= 230
    assert e["confianza"] == "media"                # 21 comparables pero con pedidos ⇒ baja un nivel
    assert e["fuente"] == "mixto"
    # sin ninguna venta y pocos pedidos: confianza baja
    g = ficha("Steam Deck OLED")
    for p in (400, 420, 410):
        anuncio(g, p)
    recalcular(g)
    e2 = estimar(g, "B")
    assert e2["confianza"] == "baja" and e2["fuente"] == "pedidos"
    assert e2["precio"] == pytest.approx(410 * 0.88, rel=0.03)


def test_backmarket_es_techo_y_ebay_comparable(limpiar):
    f = ficha("iPhone 13 128GB", "moviles")
    _mercado_con_ventas(f, 10, 300)
    with conn() as c:
        for i in range(6):
            c.execute("""insert into externos (fuente, ficha_id, grado, precio, vendido, fecha)
                         values ('ebay_vendido', %s, 'B', %s, true, %s)""", (f, 290 + i, hace(3)))
        c.execute("insert into externos (fuente, ficha_id, grado, precio) values ('backmarket', %s, 'B', 280)", (f,))
    detectar_ventas()
    recalcular(f)
    e = estimar(f, "B")
    assert e["precio"] <= 280 and e["maximo"] <= 280
    assert any(x.startswith("externo:") for x in e["comparables"])


def test_tendencia_mes_contra_mes(limpiar):
    f = ficha("Switch Lite")
    for i in range(8):
        anuncio(f, 150 + i, estado="vendido", publicado=45 + 5, fin=45)          # mes anterior ≈ 154
        anuncio(f, 135 + i, estado="vendido", publicado=10 + 5, fin=10)          # este mes ≈ 139
    detectar_ventas()
    recalcular(f)
    e = estimar(f, "B")
    assert e["tendencia"] is not None and -0.15 < e["tendencia"] < -0.05


def test_estimar_sin_datos(limpiar):
    f = ficha("Nada")
    e = estimar(f, "B")
    assert e["precio"] is None and e["confianza"] == "baja" and e["comparables"] == []


# ───────────── ventas aproximadas (11/11): anuncios nuevos/día × parte que se vende ─────────────

@pytest.fixture
def busqueda():
    """Búsqueda propia de la prueba: su ventana sale de sus anuncios (el radar pide lo más nuevo primero)."""
    with conn() as c:
        bid = c.execute("""insert into busquedas (nicho, keywords) values ('consolas', %s) returning id""",
                        (f"prueba-ventas-{next(_cont)}",)).fetchone()["id"]
    yield bid
    with conn() as c:
        c.execute("update anuncios set busqueda_id=null where busqueda_id=%s", (bid,))
        c.execute("delete from busquedas where id=%s", (bid,))


def _en_busqueda(bid, *aids):
    with conn() as c:
        c.execute("update anuncios set busqueda_id=%s where id = any(%s)", (bid, list(aids)))


def _fila_precio(fid, g="*"):
    with conn() as c:
        return c.execute("""select * from precios where ficha_id=%s and grado=%s order by fecha desc limit 1""",
                         (fid, g)).fetchone()


def test_ventas_aprox_por_anuncios_nuevos(limpiar, busqueda):
    """20 anuncios nuevos en 10 días ⇒ 2/día ⇒ 2 × 30 × 0,6 = 36 ventas/mes aprox., confianza media."""
    fid = ficha("Switch prueba ventas")
    aids = [anuncio(fid, 200 + i, publicado=0.25 + i * 0.5) for i in range(20)]   # el más antiguo: 9,75 días
    aids.append(anuncio(fid, 210, publicado=10.0))                                # marca el inicio de la ventana
    _en_busqueda(busqueda, *aids)
    recalcular(fid, ahora=AHORA)
    f = _fila_precio(fid)
    assert f["fuente_ventas"] == "estimadas"
    assert float(f["llegadas_dia"]) == pytest.approx(21 / 10, rel=0.02)
    assert float(f["ventas_mes_est"]) == pytest.approx(21 / 10 * 30 * 0.6, rel=0.02)
    assert float(f["ventas_mes"]) == float(f["ventas_mes_est"])
    assert float(f["ventas_mes_reales"]) == 0
    assert f["ajustes"]["ventas_aprox"]["confianza"] == "media" and f["ajustes"]["ventas_aprox"]["n_nuevos"] == 21
    assert f["dias_venta_est"] is None            # sin 30 días de radar, el stock visto está incompleto
    e = estimar(fid, "*")
    assert e["fuente_ventas"] == "estimadas" and e["ventas_mes"] == pytest.approx(37.8, rel=0.02)


def test_ventas_aprox_no_cuenta_republicados_repetidos_ni_averiados(limpiar, busqueda):
    fid = ficha("Switch prueba filtros")
    base = [anuncio(fid, 200, publicado=10.0), anuncio(fid, 205, publicado=5.0)]
    rep = anuncio(fid, 199, publicado=2.0, republicado_de=base[1])                    # republicado: no es nuevo
    dup = [anuncio(fid, 190, publicado=d, vendedor="v-tienda", titulo="PRUEBA Switch igual") for d in (3.0, 1.0)]
    roto = anuncio(fid, 60, publicado=4.0, problemas=["averia"])
    _en_busqueda(busqueda, *base, rep, *dup, roto)
    recalcular(fid, ahora=AHORA)
    f = _fila_precio(fid)
    # cuentan: los 2 base + 1 de los repetidos (mismo vendedor y título = el mismo objeto) ⇒ 3 en 10 días
    assert f["ajustes"]["ventas_aprox"]["n_nuevos"] == 3
    assert float(f["llegadas_dia"]) == pytest.approx(0.3, rel=0.02)
    assert f["ajustes"]["ventas_aprox"]["confianza"] == "baja"


def test_ventas_aprox_sin_ventana_suficiente_no_inventa(limpiar, busqueda):
    """La búsqueda solo llegó 10 horas atrás: con menos de un día las horas punta inflan el ritmo ⇒ no se estima."""
    fid = ficha("Switch prueba ventana corta")
    aids = [anuncio(fid, 200 + i, publicado=h / 24) for i, h in enumerate((1, 3, 5, 7, 10))]
    _en_busqueda(busqueda, *aids)
    recalcular(fid, ahora=AHORA)
    f = _fila_precio(fid)
    assert f["llegadas_dia"] is None and f["ventas_mes_est"] is None
    assert f["fuente_ventas"] == "reales" and float(f["ventas_mes"]) == 0


def test_ventas_reales_mandan_con_30_dias_de_radar(limpiar, busqueda):
    """Con ≥ 30 días siguiendo el nicho, ventas_mes = las reales (aunque la aproximación diga más)."""
    fid = ficha("Switch prueba fiable")
    viejo = anuncio(fid, 210, publicado=45.0)                      # el radar lo vio hace 45 días
    nuevos = [anuncio(fid, 200 + i, publicado=1.0 + i) for i in range(12)]
    _en_busqueda(busqueda, viejo, *nuevos)
    recalcular(fid, ahora=AHORA)
    f = _fila_precio(fid)
    assert f["fuente_ventas"] == "reales" and float(f["ventas_mes"]) == float(f["ventas_mes_reales"])
    assert f["ventas_mes_est"] is not None and float(f["ventas_mes_est"]) > 0   # se sigue guardando para comparar
    assert f["dias_venta_est"] is not None                                       # ya se ha visto el stock entero


def test_regla_de_pau_manda_lo_que_se_vende(limpiar):
    """Si se venden a 90 € y hay muchos a 120 € que no se venden, el valor es 90 €, no lo que se pide."""
    f = ficha("Mando Pro regla Pau")
    for i in range(5):     # min_ventas_solo = 5 desde el laboratorio del 13/11 (antes 3)
        anuncio(f, 90, estado="vendido", publicado=6 + i, fin=1 + i)
    for i in range(30):
        anuncio(f, 120)
    detectar_ventas()
    recalcular(f)
    e = estimar(f, "B")
    assert e["precio"] == pytest.approx(90, abs=3)
    assert e["fuente"] in ("ventas", "ventas_ajustadas")


def test_sin_ventas_no_cuentan_los_que_llevan_mucho_sin_venderse(limpiar):
    f = ficha("Consola regla viejos")
    for i in range(5):
        anuncio(f, 100, publicado=2 + i)            # recientes a 100
    for i in range(20):
        anuncio(f, 150, publicado=40 + i)           # llevan > 21 días a 150 sin venderse
    recalcular(f)
    e = estimar(f, "B")
    assert e["precio"] == pytest.approx(100 * 0.88, rel=0.04)


# ───────────── auditoría 12/11 (PS5 Slim inflada): prudencia en el precio ─────────────

def test_confianza_solo_pedidos_es_baja_y_mixto_como_mucho_media(limpiar):
    """Sin ni una venta real el precio no es fiable: confianza «baja» aunque haya 30 anuncios en venta."""
    f = ficha("PS5 Slim solo pedidos")
    for i in range(30):
        anuncio(f, 400 + (i % 6) * 10, publicado=1 + i % 5)
    recalcular(f)
    e = estimar(f, "B")
    assert e["fuente"] == "pedidos" and e["n_comparables"] >= 15
    assert e["confianza"] == "baja"
    # con pocas ventas (mixto) como mucho «media», por muchos pedidos que haya
    g = ficha("PS5 Slim mixto")
    anuncio(g, 350, estado="vendido", publicado=6, fin=1)
    for i in range(40):
        anuncio(g, 400 + (i % 6) * 10, publicado=1 + i % 5)
    detectar_ventas()
    recalcular(g)
    e2 = estimar(g, "B")
    assert e2["fuente"] == "mixto" and e2["confianza"] == "media"


def test_extras_prudentes_con_pedidos_y_nunca_sobre_p75(limpiar):
    f = ficha("PS5 Slim extras")
    for i in range(20):
        anuncio(f, 400 + (i % 5) * 10, publicado=1 + i % 5, extras={"mandos": 1})
    recalcular(f)
    fila = _fila_precio(f, "B")
    normal = estimar(f, "B", {"mandos": 1})
    con_caja = estimar(f, "B", {"mandos": 1, "caja": True})
    # caja: coeficiente 4 % por defecto ⇒ con pedidos solo la mitad (≈ +2 %), no +4,8 %
    assert con_caja["precio"] <= normal["precio"] * 1.03
    assert con_caja["ajustes_aplicados"].get("extras_limitados") in ("pedidos", "p75")
    # por muchos extras que lleve, nunca por encima del p75 de los comparables
    pack = estimar(f, "B", {"mandos": 4, "juegos": 5, "caja": True})
    assert pack["precio"] <= float(fila["p75"])
    # y con ventas reales, el tope del p75 también manda
    g = ficha("PS5 Slim extras ventas")
    _mercado_con_ventas(g, 16, 300)
    detectar_ventas()
    recalcular(g)
    fila_g = _fila_precio(g, "B")
    lleno = estimar(g, "B", {"mandos": 4, "juegos": 5, "caja": True})
    assert lleno["precio"] <= float(fila_g["p75"]) and lleno["ajustes_aplicados"]["extras_limitados"] == "p75"


def test_grado_a_sin_datos_de_a_no_se_infla(limpiar):
    """Solo anuncios B (pedidos): la A no sale de B × 1,10 sino con media subida."""
    f = ficha("PS5 Slim grado A")
    for i in range(20):
        anuncio(f, 400 + (i % 5) * 10, publicado=1 + i % 5)
    recalcular(f)
    b, a = estimar(f, "B"), estimar(f, "A")
    assert a["precio"] <= b["precio"] * 1.06
    assert a["precio"] >= b["precio"]


def test_packs_baneadas_precintadas_y_otra_capacidad_fuera(limpiar):
    f = ficha("PS5 Slim packs")
    normales = [anuncio(f, 300 + (i % 5) * 4, estado="vendido", publicado=8, fin=1 + i % 9,
                        extras={"mandos": 1, "almacenamiento_gb": 1000}) for i in range(10)]
    packs = [anuncio(f, 430, estado="vendido", publicado=8, fin=2, extras={"mandos": 2, "juegos": 3}),
             anuncio(f, 440, estado="vendido", publicado=8, fin=2, extras={"mandos": 1, "accesorios": ["auriculares"]}),
             anuncio(f, 460, estado="vendido", publicado=8, fin=2, titulo="PRUEBA PS5 Slim + mando DualSense Edge")]
    raras = [anuncio(f, 250, estado="vendido", publicado=8, fin=2, titulo="PRUEBA PS5 Slim baneada"),
             anuncio(f, 420, estado="vendido", publicado=8, fin=2, titulo="PRUEBA PS5 Slim nueva precintada"),
             anuncio(f, 260, estado="vendido", publicado=8, fin=2, extras={"almacenamiento_gb": 825})]
    detectar_ventas()
    recalcular(f)
    e = estimar(f, "B")
    assert not set(packs + raras) & set(e["comparables"])
    assert set(normales) <= set(e["comparables"])
    assert e["precio"] == pytest.approx(308, abs=8)
    lim = _fila_precio(f, "B")["ajustes"]["limpieza"]
    assert lim["packs_fuera"] == 3 and lim["excluidos"] == 2 and lim["otra_capacidad"] == 1


def test_packs_se_normalizan_si_no_hay_sueltos(limpiar):
    """Casi todo son packs: no se tiran, pero entran sin el valor de sus extras de más."""
    f = ficha("PS5 Slim casi todo packs")
    for i in range(6):
        anuncio(f, 400, publicado=1 + i, extras={"mandos": 3})
    anuncio(f, 330, publicado=2, extras={"mandos": 1})
    recalcular(f)
    e = estimar(f, "B")
    lim = _fila_precio(f, "B")["ajustes"]["limpieza"]
    assert lim["packs_normalizados"] == 6 and lim["packs_fuera"] == 0
    assert e["precio"] < 400 * 0.88 * 0.95          # 2 mandos de más ≈ −12 % sobre lo pedido con descuento


def test_estimar_excluye_el_propio_anuncio(limpiar):
    f = ficha("PS5 Slim propio")
    ids = [anuncio(f, p, publicado=2) for p in (300, 310, 320, 330, 340, 350)]
    recalcular(f)
    e = estimar(f, "B")
    # sin ventas solo cuenta la mitad barata de lo pedido: el propio anuncio es el más barato (300)
    assert ids[0] in e["comparables"]
    sin = estimar(f, "B", excluir=ids[0])
    assert ids[0] not in sin["comparables"] and sin["excluidos"] == [ids[0]]
    assert sin["n_comparables"] == e["n_comparables"] - 1
    assert sin["precio"] == e["precio"]          # quitar el propio anuncio (el más barato) nunca sube el valor
    # un id que no está en la muestra no cambia nada
    assert estimar(f, "B", excluir="prueba:no-existe")["precio"] == e["precio"]


def test_sin_ventas_manda_la_mitad_barata_y_fuera_los_nuevos(limpiar):
    """Lo barato se vende y desaparece; lo que queda caro no. Y lo nuevo/sin abrir no es comparable con un usado."""
    f = ficha("PS5 Pro mitad barata")
    for p_ in (600, 620, 650, 680, 700, 720):
        anuncio(f, p_, publicado=2)
    for p_ in (1000, 1100, 1200, 1300, 1350, 1500):
        anuncio(f, p_, publicado=2)                         # caros que no salen
    for p_ in (900, 950):
        anuncio(f, p_, publicado=2, titulo="PS5 Pro NUEVA precintada")
    recalcular(f)
    e = estimar(f, "B")
    assert e["precio"] <= 720 * 0.88 + 5                   # de la mitad barata, con el descuento de lo pedido


# ───────────── auditoría 12/11: tiendas, cebos, pocos datos y coherencia entre variantes ─────────────

def test_tiendas_y_cebos_fuera_de_la_muestra(limpiar):
    """Precio de tienda/reacondicionado no es de segunda mano; un cebo a 70 € no arrastra la mitad barata."""
    f = ficha("Galaxy cebos")
    for p_ in (240, 250, 260, 270, 280, 290, 300, 320):
        anuncio(f, p_, publicado=2)
    cebo = anuncio(f, 70, publicado=2)
    tienda = [anuncio(f, 199, publicado=2, descripcion="Producto reacondicionado. Garantía de 12 meses en nuestra tienda"),
              anuncio(f, 205, publicado=2, titulo="E594300-0 SAMSUNG GALAXY S23")]
    recalcular(f)
    e = estimar(f, "B")
    assert cebo not in e["comparables"] and not set(tienda) & set(e["comparables"])
    assert e["precio"] >= 240 * 0.88 - 5
    with conn() as c:
        aj = c.execute("select ajustes from precios where ficha_id=%s and grado='B' order by fecha desc limit 1",
                       (f,)).fetchone()["ajustes"]
    assert aj["limpieza"]["profesionales"] == 2


def test_es_profesional_y_edicion_coleccionista():
    from segundea.mercado.precios import es_excluido, es_profesional
    assert es_profesional({"titulo": "consola ps5", "descripcion": "El precio mostrado es el de venta en nuestra tienda"})
    assert es_profesional({"titulo": "E594300-0 CONSOLA PS5 SONY PLAYSTATION 5 SLIM DIGI"})
    assert not es_profesional({"titulo": "PS5 Slim", "descripcion": "Con factura de El Corte Inglés y garantía hasta 2027"})
    assert es_excluido({"titulo": "PS5 (PlayStation 5) 30 Aniversario"})
    assert es_excluido({"titulo": "Switch OLED edición limitada Zelda"})


def _fila(fid, grado, med, n, muestra=None):
    muestra = muestra if muestra is not None else [[f"x{fid}{i}", med, 1.0, "pedido"] for i in range(n)]
    return {"ficha_id": fid, "grado": grado, "mediana": float(med), "media": float(med), "p25": med * 0.9,
            "p40": med * 0.95, "p75": med * 1.1, "rapido": med * 0.9, "maximo": med * 1.2, "n_comparables": n,
            "confianza": "baja", "curva": [{"precio": med, "dias": 14}], "comparables": [m[0] for m in muestra],
            "ajustes": {"muestra": muestra}}


FICHAS_PS5 = {
    1: {"clave": "consolas|sony|ps5|digital", "nicho": "consolas", "marca": "sony", "modelo": "ps5", "variante": "digital"},
    2: {"clave": "consolas|sony|ps5|estandar", "nicho": "consolas", "marca": "sony", "modelo": "ps5", "variante": "estandar"},
    6: {"clave": "consolas|sony|ps5|pro", "nicho": "consolas", "marca": "sony", "modelo": "ps5", "variante": "pro"},
}


def test_coherencia_digital_no_vale_mas_que_con_lector():
    from segundea.mercado.coherencia import ajustar
    filas = {(1, "B"): _fila(1, "B", 415, 29), (2, "B"): _fila(2, "B", 380, 58), (6, "B"): _fila(6, "B", 735, 31)}
    ajustar(filas, FICHAS_PS5)
    assert filas[(1, "B")]["mediana"] == pytest.approx(380)
    assert filas[(1, "B")]["p40"] <= 380 and filas[(1, "B")]["ajustes"]["correcciones"][0]["motivo"] == "orden:variante"
    assert filas[(1, "B")]["ajustes"]["escala"] == pytest.approx(380 / 415, rel=1e-3)
    assert filas[(2, "B")]["mediana"] == 380 and filas[(6, "B")]["mediana"] == 735    # solo se baja la inferior


def test_coherencia_superior_con_pocos_datos_no_arrastra():
    from segundea.mercado.coherencia import ajustar
    fichas = {1: {"clave": "consolas|microsoft|xbox-series-x|digital", "nicho": "consolas", "modelo": "xbox-series-x",
                  "variante": "digital"},
              2: {"clave": "consolas|microsoft|xbox-series-x|estandar", "nicho": "consolas", "modelo": "xbox-series-x",
                  "variante": "estandar"}}
    filas = {(1, "B"): _fila(1, "B", 380, 20), (2, "B"): _fila(2, "B", 300, 2)}
    ajustar(filas, fichas)
    assert filas[(1, "B")]["mediana"] == 380                       # la de 2 anuncios no manda
    assert filas[(1, "B")]["ajustes"]["incoherencias"] == ["consolas|microsoft|xbox-series-x|estandar"]
    assert filas[(2, "B")]["confianza"] == "baja" and filas[(2, "B")]["ajustes"]["pocos_datos"]


def test_coherencia_grados_y_capacidad():
    from segundea.mercado.coherencia import ajustar, capacidad_gb, pares_orden
    assert capacidad_gb("128gb") == 128 and capacidad_gb("oled-1tb") == 1024 and capacidad_gb("estandar") is None
    fichas = {10: {"clave": "moviles|apple|iphone-15|128gb", "nicho": "moviles", "modelo": "iphone-15", "variante": "128gb"},
              11: {"clave": "moviles|apple|iphone-15|256gb", "nicho": "moviles", "modelo": "iphone-15", "variante": "256gb"},
              12: {"clave": "moviles|apple|iphone-15-pro|128gb", "nicho": "moviles", "modelo": "iphone-15-pro",
                   "variante": "128gb"},
              13: {"clave": "moviles|apple|iphone-14|128gb", "nicho": "moviles", "modelo": "iphone-14", "variante": "128gb"}}
    pares = {(a, b) for a, b, _ in pares_orden(fichas)}
    assert {(10, 11), (10, 12), (13, 10)} <= pares
    filas = {(10, "A"): _fila(10, "A", 340, 8), (10, "B"): _fila(10, "B", 360, 22), (10, "C"): _fila(10, "C", 300, 8),
             (12, "B"): _fila(12, "B", 350, 13), (13, "B"): _fila(13, "B", 330, 10)}
    ajustar(filas, fichas)
    assert filas[(10, "B")]["mediana"] == pytest.approx(340)        # B ≤ A y iPhone 15 ≤ 15 Pro
    assert filas[(13, "B")]["mediana"] == pytest.approx(330)        # 14 ≤ 15: ya se cumplía


def test_respaldo_pocos_datos_quita_absurdos_y_es_prudente():
    """Galaxy S26 Ultra 1 TB con 3 anuncios (uno a 66.330 €) y Steam Deck OLED 2 TB con uno solo a 860 €."""
    from segundea.mercado.coherencia import ajustar
    fichas = {20: {"clave": "moviles|samsung|galaxy-s26-ultra|512gb", "nicho": "moviles", "marca": "samsung",
                   "modelo": "galaxy-s26-ultra", "variante": "512gb"},
              21: {"clave": "moviles|samsung|galaxy-s26-ultra|1tb", "nicho": "moviles", "marca": "samsung",
                   "modelo": "galaxy-s26-ultra", "variante": "1tb"},
              30: {"clave": "consolas|valve|steam-deck|oled-1tb", "nicho": "consolas", "marca": "valve",
                   "modelo": "steam-deck", "variante": "oled-1tb"},
              31: {"clave": "consolas|valve|steam-deck|oled-2tb", "nicho": "consolas", "marca": "valve",
                   "modelo": "steam-deck", "variante": "oled-2tb"}}
    m21 = [["a", 1050.0, 0.35, "pedido"], ["b", 1320.0, 0.35, "pedido"], ["c", 66330.0, 0.35, "pedido"]]
    filas = {(20, "B"): _fila(20, "B", 705, 8), (21, "B"): _fila(21, "B", 1320, 3, m21),
             (30, "B"): _fila(30, "B", 540, 10), (31, "B"): _fila(31, "B", 860, 1)}
    filas[(21, "B")]["p75"] = filas[(21, "B")]["maximo"] = 66330.0
    ajustar(filas, fichas)
    f21 = filas[(21, "B")]
    assert "c" not in f21["comparables"] and f21["maximo"] < 2000 and f21["n_comparables"] == 2
    assert 705 <= f21["mediana"] < 1185                     # entre la hermana y lo suyo, nunca por encima de lo suyo
    assert f21["confianza"] == "baja" and f21["ajustes"]["respaldo"]["ficha"].endswith("512gb")
    f31 = filas[(31, "B")]
    assert f31["mediana"] == pytest.approx(0.2 * 860 + 0.8 * 540)     # n=1: pesa 1/5 lo suyo
    assert f31["confianza"] == "baja"


def test_estimar_no_se_salta_el_tope_de_coherencia(limpiar):
    """Si la fila se recortó (digital ≤ con lector), quitar el propio anuncio no puede devolver el precio sin recortar."""
    f = ficha("Digital recortada")
    ids = [anuncio(f, p_, publicado=2) for p_ in (300, 400, 500, 520, 540, 560)]
    recalcular(f)
    with conn() as c:
        fila = c.execute("select * from precios where ficha_id=%s and grado='B' order by fecha desc limit 1", (f,)).fetchone()
        aj = fila["ajustes"]
        aj["escala"] = 0.8
        aj["correcciones"] = [{"motivo": "orden:variante", "factor": 0.8}]
        tope = round(float(fila["mediana"]) * 0.8)
        c.execute("update precios set ajustes=%s::jsonb, mediana=%s where ficha_id=%s and grado='B' and fecha=%s",
                  (json.dumps(aj), tope, f, fila["fecha"]))
    sin = estimar(f, "B", excluir=ids[0])
    assert sin["precio"] <= tope


def test_ficha_sin_comparables_no_conserva_precio_viejo(limpiar):
    """Si la ficha se queda sin comparables (re-normalizada, cebos marcados), su fila de hoy se borra y estimar no
    devuelve un precio caducado."""
    f = ficha("Se queda sin datos")
    ids = [anuncio(f, p_, publicado=2) for p_ in (300, 310, 320, 330, 340)]
    recalcular(f)
    assert estimar(f, "B")["precio"] is not None
    with conn() as c:
        c.execute("update anuncios set problemas='[\"precio_incoherente\"]'::jsonb where id = any(%s)", (ids,))
    assert recalcular(f) == 0
    with conn() as c:
        assert c.execute("select count(*) n from precios where ficha_id=%s and fecha=current_date", (f,)).fetchone()["n"] == 0
        c.execute("update precios set fecha = fecha - 3 where ficha_id=%s", (f,))
    assert estimar(f, "B")["precio"] is None


# ───────────── auditoría de oportunidades 12/11: duplicados del mismo vendedor y Switch genérica ─────────────
def test_deduplicar_mismo_vendedor_mismo_texto():
    """«PS5 Slim con su factura» publicada dos veces (320 y 325 €) por el mismo vendedor era dos comparables."""
    from datetime import datetime, timezone
    from segundea.mercado.precios import _deduplicar
    desc = ("PlayStation 5 Slim con su factura de compra con caja accesorios es de disco 1tb se puede probar esta "
            "nueva oportunidad ")
    f = datetime(2026, 11, 12, tzinfo=timezone.utc)
    items = [{"id": "wallapop:pzpkl2qeg4j3", "tipo": "pedido", "precio": 320.0, "grado": "A", "vendedor": "36ewg74nkv6d",
              "titulo": "PlayStation 5 Slim 1TB con factura", "descripcion": desc, "fecha": f, "foto": None},
             {"id": "wallapop:x6qq5m8y2y6y", "tipo": "pedido", "precio": 325.0, "grado": "A", "vendedor": "36ewg74nkv6d",
              "titulo": "PlayStation 5 Slim 1TB con factura", "descripcion": desc, "fecha": f, "foto": None},
             {"id": "otro", "tipo": "pedido", "precio": 325.0, "grado": "A", "vendedor": "otro_vendedor",
              "titulo": "PlayStation 5 Slim 1TB con factura", "descripcion": desc, "fecha": f, "foto": None}]
    assert len(_deduplicar(items)) == 2


def test_coherencia_switch_generica_no_supera_v1_ni_v2():
    from segundea.mercado.coherencia import ajustar
    fichas = {30: {"clave": "consolas|nintendo|switch|generica", "nicho": "consolas", "modelo": "switch", "variante": "generica"},
              31: {"clave": "consolas|nintendo|switch|v1", "nicho": "consolas", "modelo": "switch", "variante": "v1"},
              32: {"clave": "consolas|nintendo|switch|v2", "nicho": "consolas", "modelo": "switch", "variante": "v2"}}
    filas = {(30, "B"): _fila(30, "B", 150, 40), (31, "B"): _fila(31, "B", 129, 17), (32, "B"): _fila(32, "B", 160, 20)}
    ajustar(filas, fichas)
    assert filas[(30, "B")]["mediana"] == pytest.approx(129)


def test_con_dos_ventas_la_mas_alta_es_techo(limpiar):
    """PS5 Pro (12/11): ventas reales a 500 y 650, pero lo pedido empujaba a 790 €. Con 2 ventas, techo = 650."""
    f = ficha("PS5 Pro techo ventas")
    anuncio(f, 500, estado="vendido", publicado=5, fin=1)
    anuncio(f, 650, estado="vendido", publicado=6, fin=2)
    for p_ in (800, 820, 850, 880, 900, 950, 1000, 1100):
        anuncio(f, p_, publicado=2)
    detectar_ventas()
    recalcular(f)
    e = estimar(f, "B")
    assert e["fuente"] == "mixto"
    assert e["precio"] <= 650
    # también en grado A (convertido con su factor), aunque los atípicos dejen menos ventas en su muestra
    assert estimar(f, "A")["precio"] <= 650 * 1.10 + 5
    # y al quitar un anuncio de la muestra (evaluar una oportunidad) el techo se mantiene
    with conn() as c:
        caro = c.execute("select id from anuncios where ficha_id=%s and precio=800", (f,)).fetchone()["id"]
    assert estimar(f, "A", excluir=caro)["precio"] <= 650 * 1.10 + 5


# ───────────── 13/11: «ventas» que eran timos retirados ─────────────
def test_clasificar_racimo_es_estafa_salvo_vendido():
    ctx = {"ref": 300, "dias_rapido": 14, "racimo": True}
    assert clasificar(_a(publicado_en=hace(1)), [], ctx, P, PESOS) == ("estafa", 0.0)
    assert clasificar(_a(estado="vendido"), [], ctx, P, PESOS)[0] == "vendido"


def test_ventas_supuestas_muy_por_debajo_de_las_confirmadas_no_cuentan():
    """iPhone 17 Pro Max: 4 vendidos a 950-1.100 € y «ventas rápidas» a 611-760 € (timos) ⇒ fuera las rápidas."""
    from segundea.mercado.ventas import filtrar_por_confirmadas
    f = [("v1", 278, "A", 1000, 1, "vendido", 1, None), ("v2", 278, "A", 1100, 1, "vendido", 1, None),
         ("v3", 278, "C", 950, 1, "vendido", 1, None), ("r1", 278, "A", 620, .6, "rapido", .1, None),
         ("r2", 278, "A", 845, .6, "rapido", .2, None), ("d1", 278, "A", 700, .2, "desaparecido", 2, None),
         ("o1", 9, "B", 50, .6, "rapido", 1, None)]
    buenas, fuera = filtrar_por_confirmadas(f, P)
    assert sorted(fuera) == ["d1", "r1"]
    assert {x[0] for x in buenas} == {"v1", "v2", "v3", "r2", "o1"}     # sin 3 confirmadas (ficha 9) no se filtra
    # con dos confirmadas + una propia ya hay referencia
    _, fuera = filtrar_por_confirmadas(f[:2] + f[3:4], P, [(278, "A", 1050)])
    assert fuera == ["r1"]


def test_detectar_ventas_cuentas_en_racimo(limpiar):
    f = ficha("iPhone racimo")
    for i in range(3):     # tres cuentas dadas de alta en tanda (id de Wallapop casi consecutivo)
        anuncio(f, 600, estado="desaparecido", publicado=0.3, fin=0.1, vendedor=f"w67d9op{i}ow6x")
    normal = anuncio(f, 600, estado="desaparecido", publicado=0.3, fin=0.1, vendedor="qzm41drmlozv")
    detectar_ventas()
    with conn() as c:
        motivos = {r["vendedor_id"]: r["motivo"] for r in c.execute(
            "select a.vendedor_id, v.motivo from anuncios a left join ventas v on v.anuncio_id = a.id where a.ficha_id=%s",
            (f,))}
    assert all(motivos[f"w67d9op{i}ow6x"] is None for i in range(3))
    assert motivos["qzm41drmlozv"] == "rapido"
    assert venta(normal) is not None


# ───────────── 13/11: ¿fue venta de verdad? (duplicados, chats, retiradas en bloque, cadenas) ─────────────
def test_detectar_ventas_senales_de_venta_real(limpiar):
    f = ficha("iPhone señales")
    for i in range(6):
        anuncio(f, 600 + i)
    # dos copias del mismo anuncio que desaparecen juntas: cuenta una
    d1 = anuncio(f, 600, estado="desaparecido", publicado=3, fin=0.5, vendedor="dup", titulo="PRUEBA iPhone 17 Pro plata")
    d2 = anuncio(f, 600, estado="desaparecido", publicado=3, fin=0.45, vendedor="dup", titulo="PRUEBA iPhone 17 Pro plata")
    # desaparece pero el vendedor sigue con el mismo artículo (otra foto/precio) en venta: no fue venta
    ido = anuncio(f, 620, estado="desaparecido", publicado=4, fin=0.5, vendedor="sigue", titulo="PRUEBA iPhone sigue")
    anuncio(f, 590, publicado=2, vendedor="sigue", titulo="PRUEBA iPhone sigue")
    # rápido con chats vs rápido sin chats
    con = anuncio(f, 600, estado="desaparecido", publicado=3, fin=0.5)
    sin = anuncio(f, 600, estado="desaparecido", publicado=3, fin=0.5)
    # cuenta que retira tres anuncios distintos a la vez
    bloque = [anuncio(f, 600, estado="desaparecido", publicado=3, fin=0.5, vendedor="borrada",
                      titulo=f"PRUEBA cosa {i}") for i in range(3)]
    # republicado hace 20 días: la cadena ya no es «rápida»
    viejo = anuncio(f, 600, estado="republicado", publicado=25, fin=5)
    nuevo = anuncio(f, 600, estado="desaparecido", publicado=4, fin=0.5, republicado_de=viejo)
    with conn() as c:
        c.execute("update anuncios set conversaciones=0 where id = any(%s)", ([sin] + bloque,))
        c.execute("update anuncios set conversaciones=4 where id=%s", (con,))
    detectar_ventas()
    assert [venta(d1) is None, venta(d2) is None].count(True) == 1
    assert venta(ido) is None
    pc, ps = float(venta(con)["peso"]), float(venta(sin)["peso"])
    assert ps < 0.25 < 0.6 < pc <= 0.95
    assert all(venta(b) is None or float(venta(b)["peso"]) < 0.05 for b in bloque)
    assert venta(nuevo)["motivo"] == "desaparecido" and float(venta(nuevo)["dias"]) > 20
    # reaparece el sin chats ⇒ se anula
    with conn() as c:
        c.execute("update anuncios set estado='activo', fin_en=null where id=%s", (sin,))
    detectar_ventas()
    assert venta(sin) is None


# ───────────── mediana prudente (laboratorio 13/11) ─────────────

def test_cuantil_prudente_baja_con_pocas_ventas():
    from segundea.mercado.precios import cuantil_prudente, n_efectivo
    assert cuantil_prudente(5, 0) == 0.5                       # z = 0: la mediana de siempre
    q5, q20, q100 = cuantil_prudente(5, 0.25), cuantil_prudente(20, 0.25), cuantil_prudente(100, 0.25)
    assert 0.40 < q5 < q20 < q100 < 0.5                        # más ventas ⇒ más cerca de la mediana
    assert cuantil_prudente(5, 0.5) < q5
    assert n_efectivo([1, 1, 1, 1]) == pytest.approx(4)
    assert n_efectivo([1, 0.01]) < 1.1                         # un peso casi nulo apenas cuenta


def test_mediana_prudente_solo_baja_y_respeta_el_orden():
    from segundea.mercado.precios import mediana_prudente
    pares = [(p, 1.0) for p in (200, 250, 300, 350, 400)]
    st = {"mediana": 300.0, "p40": 280.0, "p25": 250.0, "p75": 350.0}
    q = mediana_prudente(st, pares, 0.25)
    assert q is not None and q < 0.5
    assert 270 < st["mediana"] < 300                           # baja algo, no hasta el p25
    assert st["p40"] <= st["mediana"] and st["p25"] <= st["mediana"]
    # ventas idénticas: no hay incertidumbre que descontar
    st2 = {"mediana": 300.0, "p40": 300.0, "p25": 300.0}
    mediana_prudente(st2, [(300, 1.0)] * 6, 0.25)
    assert st2["mediana"] == 300
    # z = 0 o sin muestra: no toca nada
    st3 = dict(st)
    assert mediana_prudente(st3, pares, 0) is None and st3 == st


def test_recalcular_ventas_usa_mediana_prudente_y_estimar_excluir_igual(limpiar, monkeypatch):
    f = ficha("PS5 prudente")
    ids = [anuncio(f, p, estado="vendido", publicado=4, fin=1, extras={"mandos": 1})
           for p in (240, 270, 300, 330, 360, 390)]
    detectar_ventas()
    recalcular(f)
    with conn() as c:
        fila = c.execute("select * from precios where ficha_id=%s and grado='B' order by fecha desc limit 1",
                         (f,)).fetchone()
    aj = fila["ajustes"]
    assert fila["fuente"] == "ventas"
    assert aj["z_mediana_ventas"] == config.PARAMETROS_DEFECTO["z_mediana_ventas"] > 0
    assert aj["cuantil_mediana"] < 0.5
    assert float(fila["mediana"]) < aj["mediana_muestra"]           # la decisión no usa la mediana «optimista»
    assert float(fila["p40"]) <= float(fila["mediana"])
    e = estimar(f, "B")
    # quitar una venta (como hace oportunidades con el propio anuncio) aplica la misma regla y nunca sube
    sin = estimar(f, "B", excluir=ids[-1])
    assert sin["precio"] <= e["precio"]
    assert ids[-1] not in sin["comparables"]
    # sin la regla (z = 0) la mediana sería la de la muestra
    monkeypatch.setitem(config.PARAMETROS_DEFECTO, "z_mediana_ventas", 0.0)
    recalcular(f)
    with conn() as c:
        fila0 = c.execute("select * from precios where ficha_id=%s and grado='B' order by fecha desc limit 1",
                          (f,)).fetchone()
    assert float(fila0["mediana"]) > float(fila["mediana"])
    assert fila0["ajustes"]["cuantil_mediana"] is None


def test_mediana_prudente_no_toca_precios_de_pedidos(limpiar):
    f = ficha("PS5 solo pedidos")
    for p in (300, 310, 320, 330, 340, 350):
        anuncio(f, p, publicado=2)
    recalcular(f)
    with conn() as c:
        fila = c.execute("select * from precios where ficha_id=%s and grado='B' order by fecha desc limit 1",
                         (f,)).fetchone()
    assert fila["fuente"] == "pedidos" and fila["ajustes"]["cuantil_mediana"] is None
