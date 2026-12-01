"""Pruebas puras de segundea.mercado.ventas: señales de «¿fue venta de verdad?» (sin base)."""
from datetime import datetime, timedelta, timezone

from segundea.mercado import config
from segundea.mercado import ventas as vt

AHORA = datetime(2026, 11, 13, 12, tzinfo=timezone.utc)


def h(horas: float) -> datetime:
    return AHORA - timedelta(hours=horas)


def _a(id_, **kw):
    base = {"id": id_, "estado": "desaparecido", "precio": 300, "titulo": "iPhone 13 128GB Azul", "foto_hash": None,
            "publicado_en": h(48), "primera_vez": h(48), "ultima_vez": h(1), "fin_en": h(0),
            "republicado_de": None, "conversaciones": None}
    base.update(kw)
    return base


# ───────────── duplicados ─────────────

def test_duplicado_si_el_mismo_articulo_sigue_vivo_o_vendido():
    a = _a("a")
    assert vt.es_duplicado(a, [a, _a("b", estado="activo", fin_en=None, ultima_vez=AHORA)])
    assert vt.es_duplicado(a, [_a("b", estado="vendido", precio=320)])
    # misma foto aunque cambie el título
    assert vt.es_duplicado(_a("a", foto_hash="ffff0000ffff0000"),
                           [_a("b", estado="activo", titulo="otro", foto_hash="ffff0000ffff0001")])
    # otro objeto: título distinto, color distinto (casi igual pero no), o precio muy distinto
    assert not vt.es_duplicado(a, [_a("b", estado="activo", titulo="PS5 Slim")])
    assert not vt.es_duplicado(_a("a", titulo="Mando DualShock 4 PS4 Negro"),
                               [_a("b", estado="activo", titulo="Mando DualShock 4 PS4 Blanco")])
    assert not vt.es_duplicado(a, [_a("b", estado="activo", precio=150)])
    # copia anterior ya terminada antes de que empezara a: no
    assert not vt.es_duplicado(a, [_a("b", publicado_en=h(200), fin_en=h(100), ultima_vez=h(101))])
    # el anuncio del que a es republicación tampoco
    assert not vt.es_duplicado(_a("a", republicado_de="b"), [_a("b", estado="desaparecido", fin_en=h(-20))])


def test_duplicado_dos_copias_que_desaparecen_juntas_cuentan_una():
    a, b = _a("a", fin_en=h(1)), _a("b", fin_en=h(0))
    assert vt.es_duplicado(a, [a, b]) != vt.es_duplicado(b, [a, b])     # exactamente una fuera
    # la otra copia terminó mucho antes: a puede ser la venta
    c = _a("c", fin_en=h(30), ultima_vez=h(31))
    assert not vt.es_duplicado(a, [c])
    # la otra duró mucho más: a era la copia sobrante
    assert vt.es_duplicado(_a("d", fin_en=h(30), ultima_vez=h(31)), [a])


# ───────────── retirada en bloque ─────────────

def test_retirados_a_la_vez():
    a = _a("a")
    otros = [_a("b", titulo="Nintendo Switch 2", fin_en=h(1), ultima_vez=h(2)),
             _a("c", titulo="LEGO 75192", fin_en=h(2.5), ultima_vez=h(3)),
             _a("d", titulo="PS5", fin_en=h(10), ultima_vez=h(11)),                       # lejos en el tiempo
             _a("e", titulo="Xbox", estado="vendido", fin_en=h(0.5)),                      # vendido: no cuenta
             _a("f", titulo="iPhone 13 128GB Azul")]                                      # el mismo artículo
    assert vt.retirados_a_la_vez(a, [a] + otros) == 2
    # fin impreciso (el 404 llegó 3 días después de verlo vivo): no se sabe si fue a la vez
    assert vt.retirados_a_la_vez(_a("a", ultima_vez=h(72)), otros) == 0


# ───────────── pesos por señales ─────────────

def test_peso_por_senales():
    assert vt.peso_por_senales(0.6, "rapido", None, 0) == 0.6
    sin = vt.peso_por_senales(0.6, "rapido", 0, 0)
    con = vt.peso_por_senales(0.6, "rapido", 3, 0)
    assert sin < 0.3 < 0.6 < con <= vt.PESO_MAX_SUPUESTA
    assert vt.peso_por_senales(0.6, "rapido", 2, 2) < 0.6           # en bloque baja aunque haya chats
    assert vt.peso_por_senales(1.0, "vendido", 0, 3) == 1.0          # lo confirmado no se toca
    assert vt.peso_por_senales(0.0, "tienda", 5, 0) == 0.0
    assert vt.peso_por_senales(0.9, "reservado_desaparecido", 9, 0) <= vt.PESO_MAX_SUPUESTA


def test_aprender_prob_venta_por_chats():
    # vendidos: 10 % sin chats · republicados: 80 % · rápido: 45 % ⇒ (0,8 − 0,45) / (0,8 − 0,1) = 0,5
    m = ([("vendido", 0)] * 10 + [("vendido", 4)] * 90 + [("republicado", 0)] * 80 + [("republicado", 1)] * 20
         + [("rapido", 0)] * 45 + [("rapido", 2)] * 55 + [("desaparecido", 0)] * 5 + [("rapido", None)] * 500)
    apr = vt.aprender_prob_venta(m)
    assert apr["prob"]["rapido"] == 0.5
    assert "desaparecido" not in apr["prob"]                         # pocas muestras
    assert apr["lr_sin"] == round(0.1 / 0.8, 3) and apr["lr_con"] == 3.0
    base = vt.pesos_base(config.PESOS_DEFECTO, apr)
    k = 100 / (100 + vt.K_APRENDER)
    assert base["rapido"] == round(k * 0.5 + (1 - k) * 0.6, 3)
    assert base["vendido"] == 1.0 and base["desaparecido"] == config.PESOS_DEFECTO["desaparecido"]
    assert vt.pesos_base(config.PESOS_DEFECTO, apr, {"rapido": 0.6})["rapido"] == 0.6     # manda lo manual
    # sin datos (o señal que no separa) ⇒ valores por defecto
    assert vt.aprender_prob_venta([("vendido", 0)] * 5)["prob"] == {}
    plano = [("vendido", 0)] * 50 + [("republicado", 0)] * 50 + [("rapido", 0)] * 50
    assert vt.aprender_prob_venta(plano)["lr_sin"] == vt.LR_SIN_CONVERSACIONES


def test_fin_estimado_y_preciso():
    a = _a("a", ultima_vez=h(100), fin_en=h(0))
    assert not vt.preciso(a) and vt.fin_estimado(a) == h(50)
    b = _a("b")
    assert vt.preciso(b) and vt.fin_estimado(b) == h(0)
    assert vt.conversaciones_utiles(_a("c", conversaciones=0, ultima_vez=h(100))) is None
    assert vt.conversaciones_utiles(_a("c", conversaciones=0)) == 0
    assert vt.preciso(_a("v", estado="vendido", ultima_vez=h(100)))


def test_clasificar_duplicado_y_cadena():
    p, pesos = config.PARAMETROS_DEFECTO, config.PESOS_DEFECTO
    a = {"estado": "desaparecido", "precio": 300, "precio_inicial": 300, "problemas": [],
         "publicado_en": h(24 * 3), "fin_en": h(0), "ultima_vez": h(0)}
    ctx = {"ref": 300, "dias_rapido": 7}
    assert vt.clasificar(a, [], ctx, p, pesos)[0] == "rapido"
    assert vt.clasificar(a, [], {**ctx, "duplicado": True}, p, pesos) == ("duplicado", 0.0)
    assert vt.clasificar({**a, "estado": "vendido"}, [], {**ctx, "duplicado": True}, p, pesos)[0] == "vendido"
    # republicado: la cadena empezó hace 20 días ⇒ ya no es «rápido»
    assert vt.clasificar(a, [], {**ctx, "inicio": h(24 * 20)}, p, pesos)[0] == "desaparecido"


def test_supuesta_muy_cara_pesa_la_mitad():
    P = {**config.PARAMETROS_DEFECTO, "supuesta_min_frac_confirmadas": 0.75, "min_confirmadas_filtro": 3}
    f = AHORA
    filas = [("v1", 1, "B", 300, 1.0, "vendido", 3, f), ("v2", 1, "B", 310, 1.0, "vendido", 3, f),
             ("v3", 1, "B", 290, 1.0, "vendido", 3, f),
             ("caro", 1, "B", 450, 0.5, "rapido", 1, f), ("normal", 1, "B", 320, 0.5, "rapido", 1, f),
             ("caro_flojo", 1, "B", 450, 0.05, "desaparecido", 1, f)]
    buenas, fuera = vt.filtrar_por_confirmadas(filas, P)
    pesos = {x[0]: x[4] for x in buenas}
    assert pesos["caro"] == 0.25 and pesos["normal"] == 0.5 and pesos["v1"] == 1.0
    assert fuera == ["caro_flojo"]
