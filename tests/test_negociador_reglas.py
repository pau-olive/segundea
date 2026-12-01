"""Pruebas puras del negociador (sin base de datos): lector, preguntas, estrategia, ritmo y redactor."""
import random
from datetime import datetime

import pytest

from segundea.negociador import estrategia, lector, preguntas, redactor, ritmo


# ── lector ──
@pytest.mark.parametrize("texto", [
    "Mejor por bizum y te lo mando", "pásame tu whatsapp", "te paso mi número 612.345.678",
    "hazme una transferencia", "mira aquí: https://wallapop-pago.link/abc", "escríbeme a pepe@correo.es",
    "por PayPal amigos sin comisión", "mejor por fuera de wallapop"])
def test_pago_fuera_siempre(texto):
    assert lector.leer(texto, 200, 150)["intencion"] == "pago_fuera"


@pytest.mark.parametrize("texto,intencion,cifra", [
    ("vale", "acepta", None), ("Ok, trato hecho", "acepta", None), ("venga, te lo dejo", "acepta", None),
    ("por 180 te lo dejo", "contraoferta", 180), ("180€ y es tuyo", "contraoferta", 180),
    ("mínimo 175", "contraoferta", 175), ("no bajo, precio fijo", "rechaza", None),
    ("es muy poco", "rechaza", None), ("lo siento, ya está vendido", "vendido", None),
    ("solo entrega en mano, quedamos en Sants", "en_mano", None), ("me lo pienso y te digo", "espera", None),
    ("¿de qué parte eres?", "pregunta", None), ("vale, 150", "acepta", 150),
])
def test_intenciones(texto, intencion, cifra):
    r = lector.leer(texto, 200, 150)
    assert r["intencion"] == intencion, r
    if cifra is not None:
        assert r["cifra"] == cifra


def test_no_confunde_capacidad_ni_bateria_con_precio():
    assert lector.cifras_precio("iphone 13 128gb bateria al 89%", 450) == []
    assert lector.cifras_precio("pues 420", 450) == [420.0]


# ── preguntas ──
def test_preguntas_por_producto():
    assert preguntas.elegir("consolas", "PS5 digital con mando")[:2] == ["funciona", "drift"]
    assert preguntas.elegir("moviles", "iPhone 13 128GB")[0] == "icloud"
    assert "bateria" not in preguntas.elegir("moviles", "iPhone 13", extras={"bateria": 90})
    assert preguntas.elegir("lego", "Lego 75192 Halcón Milenario") == ["completo", "instrucciones", "caja"]
    assert preguntas.tipo_producto("consolas", "PS5 Slim Digital + 2 mandos") == "consola"
    assert preguntas.tipo_producto("consolas", "Mando PS5 DualSense blanco") == "mando"
    assert preguntas.evaluar("completo, la caja la tiré", ["completo", "caja"])["problemas"][0]["id"] == "caja"


def test_evaluar_respuestas():
    ev = preguntas.evaluar("Funciona perfecto, sin drift, nada de ruido", ["funciona", "drift", "ruido"])
    assert ev["problemas"] == [] and ev["sin_responder"] == []
    ev = preguntas.evaluar("va bien pero el mando derecho tiene algo de drift", ["funciona", "drift"])
    assert [p["id"] for p in ev["problemas"]] == ["drift"]
    ev = preguntas.evaluar("tiene icloud de mi hijo, no sé la contraseña", ["icloud"])
    assert ev["problemas"][0]["efecto"] == "descartar"
    ev = preguntas.evaluar("batería al 78%", ["icloud", "bateria"])
    assert ev["problemas"][0]["pct"] == 0.12 and ev["criticas_sin_responder"] == ["icloud"]
    nuevo, motivo = preguntas.aplicar(200, [{"efecto": "bajar", "pct": 0.10, "motivo": "drift"}])
    assert nuevo == 180 and motivo is None
    assert preguntas.aplicar(200, [{"efecto": "descartar", "pct": 0, "motivo": "no funciona"}])[0] is None


# ── estrategia ──
@pytest.mark.parametrize("a,m", [(150, 200), (340, 390), (40, 52), (500, 520), (100, 100), (180, 330)])
def test_escalera_decreciente_y_sin_pasar_maximo(a, m):
    e = estrategia.escalera(a, m)
    assert e[0] == a and e[-1] <= m
    assert len(e) - 1 <= 3                                  # 2-3 subidas como mucho
    subidas = [e[i] - e[i - 1] for i in range(1, len(e))]
    assert all(s > 0 for s in subidas)
    assert all(subidas[i] < subidas[i - 1] for i in range(1, len(subidas)))


def test_limites_respetan_pedido_y_tope():
    a, m = estrategia.limites(300, 500, pedido=420, tope_articulo=400)
    assert m <= 400 and a <= m
    a, m = estrategia.limites(None, None, pedido=100)
    assert m <= 100 and a < m
    # la apertura de oportunidades (márgenes por nicho) se respeta tal cual, solo con los candados
    assert estrategia.limites(100, 200, pedido=250) == (100, 200)
    assert estrategia.limites(260, 200, pedido=250) == (200, 200)


def _ctx(**k):
    base = {"fase": "oferta", "pedido": 250, "maximo": 200, "escalera": [160, 180, 192, 200], "paso": 0,
            "oferta": 160, "tope_dicho": False}
    base.update(k)
    return base


def test_contraoferta_por_encima_del_maximo_sube_y_luego_tope():
    d = estrategia.decidir(_ctx(), {"intencion": "contraoferta", "cifra": 230})
    assert d["accion"] == "subida" and d["precio"] == 180
    d = estrategia.decidir(_ctx(paso=2, oferta=192), {"intencion": "contraoferta", "cifra": 225})
    assert d["accion"] == "tope" and d["precio"] == 200
    d = estrategia.decidir(_ctx(paso=3, oferta=200, tope_dicho=True), {"intencion": "contraoferta", "cifra": 220})
    assert d["accion"] == "despedida" and d["estado"] == "perdida"


def test_contraoferta_dentro_del_maximo_cerca_se_acepta():
    d = estrategia.decidir(_ctx(paso=1, oferta=180), {"intencion": "contraoferta", "cifra": 185})
    assert d["accion"] == "aceptar" and d["precio"] == 185 and d["estado"] == "cerrada"


def test_nunca_por_encima_del_maximo():
    for cifra in range(150, 260, 3):
        for paso, oferta in [(0, 160), (1, 180), (2, 192), (3, 200)]:
            d = estrategia.decidir(_ctx(paso=paso, oferta=oferta), {"intencion": "contraoferta", "cifra": cifra})
            assert d["precio"] is None or d["precio"] <= 200


def test_seguridad_gana_a_todo():
    for it, estado in [("pago_fuera", "humano"), ("en_mano", "humano"), ("vendido", "perdida")]:
        assert estrategia.decidir(_ctx(), {"intencion": it, "cifra": None})["estado"] == estado


# ── ritmo ──
def test_nunca_de_madrugada():
    rng = random.Random(1)
    for h in range(24):
        for mnt in (0, 40):
            t = ritmo.programar(datetime(2026, 11, 9, h, mnt, tzinfo=ritmo.ESPANA), rng)
            assert ritmo.es_horario(t), t
    t = ritmo.programar(datetime(2026, 11, 9, 23, 30, tzinfo=ritmo.ESPANA), rng)
    assert t.day == 10 and t.hour >= 8
    t = ritmo.programar(datetime(2026, 11, 9, 10, 0, tzinfo=ritmo.ESPANA), rng)
    assert 3 <= (t - datetime(2026, 11, 9, 10, 0, tzinfo=ritmo.ESPANA)).total_seconds() / 60 <= 26


# ── redactor ──
def test_mensajes_variados_y_con_precio():
    textos = set()
    for i in range(40):
        rng = random.Random(i)
        t = redactor.redactar("oferta", {"precio": 180, "precio_mercado": 230, "nicho": "consolas"}, rng)
        assert "180" in t and len(t) < 300
        textos.add(t)
    assert len(textos) >= 30          # no son plantillas repetidas


def test_no_repite_en_la_misma_negociacion():
    rng, usadas = random.Random(3), set()
    vistos = [redactor.redactar("subida", {"precio": p}, rng, usadas).split(" ")[0:3] for p in (170, 180, 185)]
    assert len({tuple(v) for v in vistos}) == 3


# ── capa IA (sin llamar a la API: se sustituye la petición) ──
def test_ia_redactar_valida_cifras_y_prohibidos(monkeypatch):
    from segundea.negociador import ia
    ctx = {"precio": 180, "precio_mercado": None, "pedido": 250, "titulo": "PS5"}
    monkeypatch.setattr(ia, "_pedir_json", lambda *a, **k: {"mensaje": "Te puedo dar 180 € y lo compro hoy por la app"})
    assert ia.redactar("oferta", ctx, [], "Te ofrezco 180 €.") == "Te puedo dar 180 € y lo compro hoy por la app"
    monkeypatch.setattr(ia, "_pedir_json", lambda *a, **k: {"mensaje": "Te doy 200 €"})        # cifra inventada
    assert ia.redactar("oferta", ctx, [], "Te ofrezco 180 €.") is None
    monkeypatch.setattr(ia, "_pedir_json", lambda *a, **k: {"mensaje": "180 € por bizum?"})    # pago fuera
    assert ia.redactar("oferta", ctx, [], "Te ofrezco 180 €.") is None
    monkeypatch.setattr(ia, "_pedir_json", lambda *a, **k: None)                               # error de API
    assert ia.redactar("oferta", ctx, [], "Te ofrezco 180 €.") is None


def test_ia_interpretar_no_se_inventa_la_cifra(monkeypatch):
    from segundea.negociador import ia
    monkeypatch.setattr(ia, "_pedir_json", lambda *a, **k: {"intencion": "contraoferta", "cifra": 190, "pregunta": None,
                                                            "problemas": [], "respondidas": []})
    assert ia.interpretar("doscientos y es tuyo", {})["intencion"] == "desconocido"
    assert ia.interpretar("190 y es tuyo", {})["cifra"] == 190


def test_sin_clave_no_hay_ia(monkeypatch):
    from segundea.negociador import ia
    monkeypatch.setattr(ia.config, "ANTHROPIC_API_KEY", "")
    assert ia.disponible() is False


def test_limites_nunca_ofrece_0_euros():
    """Anuncio de 1 € con apertura 0,9: el redondeo no puede dejar la oferta en 0 €."""
    from segundea.negociador import estrategia as E
    a, m = E.limites(0.9, 1.0, 1.0)
    assert a >= 0.9 and a <= m <= 1.0
    assert E.escalera(a, m)[0] > 0
    a, m = E.limites(0.5, 0.8, 0.8)          # aún más barato: ofrece lo que hay, nunca 0
    assert 0 < a <= m <= 0.8
