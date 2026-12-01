"""Atención a compradores: reglas puras (lector, escalera de bajadas, decisión de precio, textos, horario).
No necesitan base de datos."""
import random
from datetime import datetime

from segundea.atencion import estrategia, lector, nucleo, redactor
from segundea.negociador import ritmo


# ───────────── lector ─────────────
def test_lector_preguntas_tipicas():
    casos = {
        "Hola, ¿sigue disponible?": ["disponible"],
        "¿Haces envío?": ["envio"],
        "¿Se puede recoger en mano?": ["recogida"],
        "¿Qué incluye? ¿Lleva caja?": ["incluye"],
        "¿Funciona todo bien?": ["funciona"],
        "¿Qué tal de batería?": ["bateria"],
        "¿Tiene factura?": ["factura"],
        "¿Me puedes mandar más fotos?": ["fotos"],
    }
    for texto, temas in casos.items():
        l = lector.leer(texto, 420)
        assert l["intencion"] == "preguntas", (texto, l)
        for t in temas:
            assert t in l["temas"], (texto, l)


def test_lector_varias_preguntas_en_orden():
    l = lector.leer("Buenas, ¿funciona bien y haces envío?", 420)
    assert l["temas"][:2] == ["funciona", "envio"]


def test_lector_ofertas_y_regateo():
    assert lector.leer("Te doy 150", 420)["intencion"] == "oferta"
    assert lector.leer("te doy 150", 420)["cifra"] == 150
    assert lector.leer("¿Me lo dejarías en 380€?", 420)["cifra"] == 380
    assert lector.leer("380?", 420)["intencion"] == "oferta"
    assert lector.leer("¿Cuál es el precio final?", 420)["intencion"] == "regateo"
    assert lector.leer("Es un poco caro, ¿me haces descuento?", 420)["intencion"] == "regateo"
    # la cifra de nuestra contraoferta = acepta
    l = lector.leer("vale, 365", 420, 365)
    assert l["intencion"] == "acepta" and l["cifra"] == 365
    # capacidades y modelos no son ofertas
    assert lector.leer("¿Es la de 825 gb?", 420)["intencion"] != "oferta"


def test_lector_acepta_fuerte_y_debil():
    assert lector.leer("Vale, me lo quedo", 420)["fuerte"] is True
    assert lector.leer("ok", 420)["intencion"] in ("acepta", "gracias")
    assert not lector.leer("ok", 420).get("fuerte")


def test_lector_seguridad():
    for texto in ["¿Te hago un Bizum?", "Pásame tu whatsapp y hablamos", "Llámame al 612.345.678",
                  "escríbeme a pepe@correo.es", "Te pago en efectivo cuando lo recoja", "Mira este enlace https://x.co/abc",
                  "Te lo recoge mi mensajero de DHL", "¿Me das tu número de teléfono?", "Te mando un código de verificación"]:
        assert lector.leer(texto, 420)["intencion"] == "seguridad", texto


def test_lector_insultos_y_spam():
    assert lector.leer("eres un gilipollas", 420)["intencion"] == "insulto"
    assert lector.leer("Vete a la mierda con ese precio", 420)["intencion"] == "insulto"
    assert lector.leer("Gana dinero con criptomonedas desde casa", 420)["intencion"] == "spam"
    # «de puta madre» o «paso a recogerlo» no son insultos ni rechazos
    assert lector.leer("Está de puta madre, ¿sigue disponible?", 420)["intencion"] == "preguntas"
    assert lector.leer("Paso a recogerlo mañana?", 420)["intencion"] == "preguntas"


def test_lector_saludo_gracias_desconocido():
    assert lector.leer("Hola!", 420)["intencion"] == "saludo"
    assert lector.leer("Muchas gracias", 420)["intencion"] == "gracias"
    assert lector.leer("¿Me lo cambias por una bici de montaña?", 420)["intencion"] == "desconocido"


# ───────────── estrategia ─────────────
def test_escalera_baja_hasta_el_suelo_con_bajadas_decrecientes():
    esc = estrategia.escalera(420, 345)
    assert esc == sorted(esc, reverse=True) and esc[-1] == 345 and esc[0] < 420
    bajadas = [420 - esc[0]] + [esc[i - 1] - esc[i] for i in range(1, len(esc))]
    assert all(b > 0 for b in bajadas)
    assert bajadas[0] >= bajadas[-1]
    assert estrategia.escalera(300, 310) == []           # sin margen: precio fijo


def test_suelo_se_redondea_hacia_arriba():
    assert estrategia.escalera(420, 343.2)[-1] == 345


def test_decidir_oferta():
    esc = estrategia.escalera(420, 345)
    d = estrategia.decidir_oferta(150, 420, 345, esc, None)        # ridícula
    assert d["accion"] == "contraofertar" and d["ridicula"] and d["precio"] == esc[0]
    d = estrategia.decidir_oferta(250, 420, 345, esc, esc[0])      # baja: solo un escalón más
    assert d["accion"] == "contraofertar" and d["precio"] == esc[1]
    d = estrategia.decidir_oferta(300, 420, 345, esc, esc[-1])     # en el suelo: tope
    assert d["accion"] == "tope" and d["precio"] == 345
    d = estrategia.decidir_oferta(esc[1], 420, 345, esc, esc[0])   # ofrece el escalón siguiente: aceptar
    assert d["accion"] == "aceptar" and d["precio"] == esc[1]
    d = estrategia.decidir_oferta(450, 420, 345, esc, None)        # ofrece más de lo publicado: lo publicado
    assert d["accion"] == "aceptar" and d["precio"] == 420
    for cifra in range(100, 420, 7):                                # nunca por debajo del suelo
        for actual in [None] + esc:
            d = estrategia.decidir_oferta(cifra, 420, 345, esc, actual)
            assert d["precio"] >= 345


def test_decidir_regateo_sin_margen():
    d = estrategia.decidir_regateo(300, 310, [], None)
    assert d["accion"] == "tope" and d["precio"] == 300


# ───────────── redactor ─────────────
ART = {"titulo": "PS5 Digital", "nicho": "consolas", "grado": "B", "extras": {"mandos": 2, "caja": True, "juegos": 1},
       "problemas": [], "arreglo_id": "joystick_drift", "publicado": 420}


def test_textos_con_datos_reales():
    rng = random.Random(1)
    t, faltan, humano = redactor.responder_temas(["incluye", "estado", "funciona"], ART, {}, rng, set())
    assert "2 mandos" in t and "caja" in t and "joystick" in t and not faltan and not humano
    t, faltan, humano = redactor.responder_temas(["factura"], ART, {}, rng, set())
    assert faltan == ["factura"] and humano and t     # no lo sabe: neutro y a Pau, pero contesta


def test_textos_variados_y_sin_contacto():
    usadas = set()
    textos = {redactor.redactar("contraofertar", {"precio": 390}, random.Random(i), usadas) for i in range(8)}
    assert len(textos) >= 5
    for t in textos:
        assert "390" in t and "whatsapp" not in t.lower() and "bizum" not in t.lower()


# ───────────── horario 9-22 h ─────────────
def test_programar_en_horario():
    rng = random.Random(3)
    noche = datetime(2026, 11, 9, 23, 30, tzinfo=ritmo.ESPANA)
    m = nucleo.programar(noche, rng)
    assert m.day == 10 and 9 <= m.hour < 22
    tarde = datetime(2026, 11, 9, 17, 0, tzinfo=ritmo.ESPANA)
    m = nucleo.programar(tarde, rng)
    assert 2 * 60 <= (m - tarde).total_seconds() <= 21 * 60
    madrugada = datetime(2026, 11, 9, 6, 0, tzinfo=ritmo.ESPANA)
    assert nucleo.programar(madrugada, rng).hour == 9
