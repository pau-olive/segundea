"""Pruebas de segundea.oportunidades: cálculo puro y puntuación contra la base de desarrollo.
Usa un `segundea.mercado.estimar` falso (precios sintéticos) y anuncios/fichas con id 'prueba:*'
que se borran al terminar. Requiere DATABASE_URL a una base con el esquema + migraciones."""
import sys
import types
from datetime import datetime, timedelta, timezone

import pytest

from segundea.oportunidades import calculo as K

# ───────────── estimar falso ─────────────
PRECIOS = {}          # (ficha_id, grado) -> dict de estimar


TIEMPOS = {}          # (ficha_id, grado) -> parámetros de mercado.tiempos (por defecto, ninguno)
SIN_PROPIO = {}       # (ficha_id, grado) -> dict de estimar cuando se excluye el propio anuncio
LLAMADAS_EXCLUIR = []


def _estimar_falso(ficha_id, grado, extras=None, excluir=None):
    r = PRECIOS.get((ficha_id, grado))
    if r is None:
        return None
    if excluir:
        LLAMADAS_EXCLUIR.append(list(excluir))
        r = SIN_PROPIO.get((ficha_id, grado), r)
    r = dict(r)
    if (extras or {}).get("cargador"):
        r["precio"] = r["precio"] + 8
    return r


def ref(precio, conf="alta", n=20, dias=6):
    return {"precio": precio, "rango": [precio * 0.9, precio * 1.1], "rapido": precio * 0.9,
            "maximo": precio * 1.1, "confianza": conf, "n_comparables": n, "ventas_mes": 15,
            "dias_mediana": dias, "tendencia": 0, "curva": [], "ajustes_aplicados": {}, "comparables": []}


@pytest.fixture(autouse=True)
def mercado_falso(monkeypatch):
    mod = types.ModuleType("segundea.mercado")
    mod.estimar = _estimar_falso
    monkeypatch.setitem(sys.modules, "segundea.mercado", mod)
    # sin modelo de supervivencia salvo que la prueba lo ponga (TIEMPOS): resultados deterministas
    from segundea.mercado import tiempos as _T
    monkeypatch.setattr(_T, "modelo_de", lambda fid, g: TIEMPOS.get((fid, g)))
    TIEMPOS.clear()
    PRECIOS.clear()
    SIN_PROPIO.clear()
    LLAMADAS_EXCLUIR.clear()
    yield


AJ = {"envio_medio": {"consolas": 7}, "envio_venta_medio": {}, "comision_venta_pct": 0,
      "material_medio": {"consolas": 1.5}, "horas_base": {"consolas": 0.5}, "euro_hora": 12,
      "iva_rebu": True, "perdidas_pct": 0.08}


# ───────────── cálculo puro ─────────────
def test_desglose_via_a_cuadra():
    d = K.desglose_via(precio_venta=300, compra=200, nicho="consolas", aj=AJ, mano=False, ref=ref(300))
    assert d["envio_compra"] == 7 and d["coste_horas"] == 6 and d["material"] == 1.5
    assert d["iva_rebu"] == round(100 * 21 / 121, 2)        # 17.36
    assert d["perdidas"] == 8.0
    assert d["beneficio"] == round(300 - 200 - 7 - 16 - 1.5 - 6 - 17.36 - 8, 2)   # 16 = protección 8 % de 200
    assert d["rentabilidad"] == round(d["beneficio"] / (200 + 7 + 16 + 1.5), 3)
    assert d["prob_14d"] == pytest.approx(0.802, abs=0.01)  # mediana 6 días


def test_en_mano_sin_envio_y_sin_iva_si_no_hay_margen():
    d = K.desglose_via(precio_venta=100, compra=120, nicho="consolas", aj=AJ, mano=True, ref=ref(100))
    assert d["envio_compra"] == 0 and d["iva_rebu"] == 0 and d["perdidas"] == 0
    assert d["beneficio"] < 0


def test_via_b_riesgo_segun_contrato():
    arr = {"id": "joystick_drift", "nombre": "x", "coste_pieza": 8, "minutos": 30, "exito": 0.9, "se_hacer": True}
    d = K.desglose_via(precio_venta=40, compra=15, nicho="consolas", aj=AJ, mano=False, ref=ref(40),
                       arreglo=arr, valor_recuperable=12)
    assert d["riesgo"] == round(0.1 * (15 + 8 - 12), 2)
    assert d["horas"] == 1.0 and d["coste_horas"] == 12 and d["pieza"] == 8
    assert d["prob_14d"] == pytest.approx(K.prob_vender(6) * 0.9, abs=0.002)


def test_haversine():
    assert K.haversine_km(41.3874, 2.1686, 40.4168, -3.7038) == pytest.approx(505, abs=5)   # BCN-Madrid
    assert K.haversine_km(None, 2, 3, 4) is None


def test_problemas_en_texto_y_negaciones():
    assert K.problema_excluyente([], "PS5 no enciende, para piezas") == "no_enciende"
    assert K.problema_excluyente(["icloud"], "iphone perfecto") == "icloud"
    assert K.problema_excluyente([], "iPhone con la pantalla rota") == "pantalla_rota"
    assert K.problema_excluyente([], "Nunca se ha mojado, sin pantalla rota ni golpes") is None
    assert K.problema_excluyente([], "Si no funciona te devuelvo el dinero") is None
    assert K.problema_excluyente([], "Consola sin probar, la encontré en el trastero") == "sin_probar"
    assert K.problema_excluyente([], "Funciona perfectamente") is None


def test_banderas_y_riesgo():
    an = {"precio": 100, "titulo": "PS5", "descripcion": "Pago por bizum, escríbeme al whatsapp",
          "imagenes": ["a"], "lat": 41, "lon": 2}
    b = K.banderas_de(anuncio=an, precio_mercado=300, confianza="alta", via="A", se_hacer=None,
                      dias_publicado=90, iguales_vendedor=4, dias_vendedor=3)
    for x in ("precio_sospechoso", "pago_fuera", "pocas_fotos", "anuncio_viejo", "vendedor_muchos_iguales",
              "vendedor_nuevo"):
        assert x in b
    assert K.riesgo_de(b) == "alto"
    limpio = K.banderas_de(anuncio={"precio": 250, "titulo": "PS5", "descripcion": "Perfecta, con caja y ticket",
                                    "imagenes": [1, 2, 3, 4], "lat": 41, "lon": 2},
                           precio_mercado=300, confianza="alta", via="A", se_hacer=None, dias_publicado=2,
                           iguales_vendedor=1, dias_vendedor=None)
    assert limpio == [] and K.riesgo_de(limpio) == "bajo"
    assert K.riesgo_de(["confianza_media", "con_arreglo"]) == "medio"
    canarias = K.banderas_de(anuncio={"precio": 250, "titulo": "x", "descripcion": "y" * 30, "imagenes": [1, 2, 3],
                                      "lat": 28.1, "lon": -15.4, "cp": "35001"}, precio_mercado=300,
                             confianza="alta", via="A", se_hacer=None, dias_publicado=1, iguales_vendedor=0,
                             dias_vendedor=None)
    def solo_texto(desc):
        return K.banderas_de(anuncio={"precio": 250, "titulo": "Galaxy S23", "descripcion": desc,
                                      "imagenes": [1, 2, 3], "lat": 41, "lon": 2}, precio_mercado=300,
                             confianza="alta", via="A", se_hacer=None, dias_publicado=1, iguales_vendedor=0,
                             dias_vendedor=None)
    assert "defecto_mencionado" in solo_texto("La cámara gran angular está rota, lo demás bien")
    assert solo_texto("Nada roto, todo funciona y con caja") == []
    assert canarias == ["fuera_peninsula", "canarias"] and K.riesgo_de(canarias) == "medio"


def test_nota_ordena_con_sentido():
    top = K.nota_de(120, 0.6, 0.85, "bajo", "alta")
    justo = K.nota_de(31, 0.21, 0.5, "bajo", "alta")
    arriesgado = K.nota_de(120, 0.6, 0.85, "alto", "alta")
    dudoso = K.nota_de(120, 0.6, 0.85, "bajo", "media")
    assert 0 <= justo < arriesgado < dudoso < top <= 100
    assert K.nota_de(500, 5, 1, "bajo", "baja") == 0
    assert K.nota_de(10**6, 100, 1, "bajo", "alta") <= 100
    # chollo «demasiado bueno» con riesgo alto no supera a uno normal y limpio
    assert K.nota_de(250, 6, 0.8, "alto", "alta", sospechoso=True) < K.nota_de(60, 0.3, 0.7, "bajo", "alta")


def test_maximo_y_apertura():
    def calc(x):
        return K.desglose_via(precio_venta=300, compra=x, nicho="consolas", aj=AJ, mano=False, ref=ref(300))
    mx = K.maximo_compra(calc, 30, 0.2, 400)
    assert calc(mx)["beneficio"] >= 30 and calc(mx)["rentabilidad"] >= 0.2
    assert calc(mx + 1)["beneficio"] < 30 or calc(mx + 1)["rentabilidad"] < 0.2
    assert K.maximo_compra(lambda x: {"beneficio": -1, "rentabilidad": -1}, 30, 0.2, 400) is None
    d = K.descuento_apertura(dias_publicado=1, bajadas=False, favoritos=None, conversaciones=None)
    assert d == 0.18
    assert K.descuento_apertura(dias_publicado=60, bajadas=True, favoritos=0, conversaciones=0) == 0.25
    assert K.descuento_apertura(dias_publicado=0, bajadas=False, favoritos=30, conversaciones=9) == 0.15
    assert K.apertura_de(200, 150, 0.18) == 150            # nunca por encima del máximo
    assert K.apertura_de(200, 190, 0.18) == 160


def test_prob_con_curva():
    r = ref(300)
    r["curva"] = [{"precio": 250, "dias": 3, "p14": 0.95}, {"precio": 310, "dias": 10, "p14": 0.6}]
    assert K.prob_14d_de(r, 300) == (10, 0.6)


# ───────────── contra la base ─────────────
from segundea.db import conn  # noqa: E402


@pytest.fixture
def base():
    """Crea fichas y deja una función para crear anuncios de prueba; lo borra todo al final."""
    creados = []
    with conn() as c:
        f1 = c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre)
                          values ('prueba|ps5|digital','consolas','sony','ps5','digital','PS5 Digital (prueba)')
                          on conflict (clave) do update set nombre=excluded.nombre returning id""").fetchone()["id"]
        f3 = c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre)
                          values ('prueba|iphone-13','moviles','apple','iphone-13','128gb','iPhone 13 (prueba)')
                          on conflict (clave) do update set nombre=excluded.nombre returning id""").fetchone()["id"]
        f4 = c.execute("""insert into fichas (clave, nicho, marca, modelo, nombre)
                          values ('prueba|lego|75192','lego','lego','75192','LEGO 75192 (prueba)')
                          on conflict (clave) do update set nombre=excluded.nombre returning id""").fetchone()["id"]
        f5 = c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre)
                          values ('prueba|ipad-air-5','moviles','apple','ipad-air-5','64gb','iPad Air 5 (prueba)')
                          on conflict (clave) do update set nombre=excluded.nombre returning id""").fetchone()["id"]
        f2 = c.execute("""insert into fichas (clave, nicho, marca, modelo, nombre)
                          values ('prueba|dualsense','consolas','sony','dualsense','DualSense (prueba)')
                          on conflict (clave) do update set nombre=excluded.nombre returning id""").fetchone()["id"]
        c.execute("delete from stock where anuncio_id like 'prueba:%'")

    def anuncio(sufijo, precio, ficha=f1, grado="B", descripcion="Funciona perfecta, con caja y dos mandos.",
                lat=41.39, lon=2.17, envio=True, estado="activo", problemas=(), imagenes=4, publicado_dias=1,
                vendedor="v1", favoritos=None, precio_inicial=None, arreglable=(), nicho=None):
        aid = f"prueba:{sufijo}"
        creados.append(aid)
        pub = datetime.now(timezone.utc) - timedelta(days=publicado_dias)
        with conn() as c:
            c.execute("delete from oportunidades where anuncio_id=%s", (aid,))
            c.execute("delete from oportunidades_descartes where anuncio_id=%s", (aid,))
            c.execute("delete from negociaciones where anuncio_id=%s", (aid,))
            c.execute("delete from stock where anuncio_id=%s", (aid,))
            c.execute("delete from anuncios where id=%s", (aid,))
            c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, descripcion, precio,
                           precio_inicial, vendedor_id, lat, lon, envio, imagenes, estado, publicado_en, ficha_id,
                           grado, problemas, arreglable, normalizado_en, favoritos)
                         values (%s,'prueba',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s::jsonb,
                                 %s::jsonb, now(), %s)""",
                      (aid, sufijo, nicho or "consolas", f"Anuncio {sufijo}", descripcion, precio, precio_inicial or precio, vendedor,
                       lat, lon, envio, __import__("json").dumps(["x"] * imagenes), estado, pub, ficha, grado,
                       __import__("json").dumps(list(problemas)), __import__("json").dumps(list(arreglable)),
                       favoritos))
        return aid

    yield types.SimpleNamespace(f1=f1, f2=f2, f3=f3, f4=f4, f5=f5, anuncio=anuncio)
    with conn() as c:
        for aid in creados:
            c.execute("delete from oportunidades where anuncio_id=%s", (aid,))
            c.execute("delete from negociaciones where anuncio_id=%s", (aid,))
            c.execute("delete from stock where anuncio_id=%s", (aid,))
            c.execute("delete from anuncios where id=%s", (aid,))
        c.execute("delete from fichas where clave like 'prueba|%%' and id not in (select ficha_id from anuncios where ficha_id is not null)")


def _descarte(aid):
    with conn() as c:
        r = c.execute("select motivo from oportunidades_descartes where anuncio_id=%s", (aid,)).fetchone()
    return r and r["motivo"]


def test_puntuar_buena_oportunidad(base):
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("buena", 220)
    o = puntuar(aid)
    assert o and o["via"] == "A" and o["beneficio"] >= 30 and o["riesgo"] == "bajo"
    assert o["desglose"]["A"]["envio_compra"] == 0                   # en Barcelona: en mano
    assert o["distancia_km"] < 5
    # apertura: apunta a rent_objetivo (25 % en consolas) pero sin bajar del 15 % ni pasar del 92 % de lo pedido
    assert o["apertura"] <= o["maximo"] and 220 * 0.85 <= o["apertura"] <= 220 * 0.92
    assert o["desglose"]["margen"]["clave"] == "consolas" and o["desglose"]["precio_objetivo"] >= o["apertura"]
    assert o["maximo"] >= 220
    with conn() as c:
        fila = c.execute("select * from oportunidades where anuncio_id=%s", (aid,)).fetchone()
    assert fila["estado"] == "nueva" and float(fila["nota"]) == o["nota"]


@pytest.mark.parametrize("caso,kwargs,motivo", [
    ("roto", {"problemas": ["pantalla_rota"]}, "problema:pantalla_rota"),
    ("texto_roto", {"descripcion": "No enciende, la vendo para piezas"}, "problema:no_enciende"),
    ("sin_ficha", {"ficha": None}, "sin_ficha"),
    ("caro", {"precio": 450}, "por_encima_del_tope"),
    ("poco_margen", {"precio": 290}, "beneficio_bajo"),
    ("reservado", {"estado": "reservado"}, "no_activo"),
])
def test_descartes(base, caso, kwargs, motivo):
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    precio = kwargs.pop("precio", 200)
    if "ficha" in kwargs and kwargs["ficha"] is None:
        kwargs["ficha"] = None
    aid = base.anuncio(caso, precio, **kwargs)
    assert puntuar(aid) is None
    assert _descarte(aid) == motivo


def test_confianza_baja_y_rentabilidad(base):
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320, conf="alta", n=2)        # < 3 comparables ⇒ ni siquiera orientativa
    aid = base.anuncio("pocos", 150)
    assert puntuar(aid) is None and _descarte(aid) == "confianza_baja"
    # beneficio > 30 pero rentabilidad < 15 % (rent_min de consolas): 430 de venta, 365 de compra
    PRECIOS[(base.f1, "B")] = ref(430)
    aid = base.anuncio("rentab", 365)
    assert puntuar(aid) is None and _descarte(aid) == "rentabilidad_baja"
    # a 345 deja ~16 %: con el 20 % global se descartaba, con el margen de consolas (15 %) sale
    assert puntuar(base.anuncio("rentab2", 345)) is not None


def test_lejos_con_envio_cuenta_envio(base):
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("madrid", 200, lat=40.41, lon=-3.70)
    o = puntuar(aid)
    assert o["desglose"]["A"]["envio_compra"] == 7 and o["distancia_km"] > 400


def test_via_b_mando_con_drift(base):
    from segundea.oportunidades import puntuar
    with conn() as c:
        sabe = c.execute("select se_hacer from arreglos where id='joystick_drift'").fetchone()["se_hacer"]
        c.execute("update arreglos set se_hacer=false where id='joystick_drift'")
    try:
        PRECIOS[(base.f2, "D")] = ref(15)
        PRECIOS[(base.f2, "B")] = ref(130)
        aid = base.anuncio("drift", 20, ficha=base.f2, grado="D",
                           descripcion="Mando DualSense con drift en el joystick izquierdo, el resto bien")
        o = puntuar(aid)
        assert o and o["via"] == "B" and o["arreglo_id"] == "joystick_drift"
        assert "arreglo_que_no_sabes_hacer" in o["banderas"]
        b = o["desglose"]["B"]
        assert b["riesgo"] == round(0.1 * (20 + 8 - 15), 2) and b["beneficio"] >= 50
        # máximo de la vía B: deja beneficio_min_arreglo
        assert o["maximo"] >= 20
        # con el arreglo marcado como «lo sé hacer» desaparece la bandera
        with conn() as c:
            c.execute("update arreglos set se_hacer=true where id='joystick_drift'")
        o = puntuar(aid)
        assert "arreglo_que_no_sabes_hacer" not in o["banderas"]
        # mandos (subnicho): la vía B se mide con neto_min 12, no con beneficio_min_arreglo 50
        PRECIOS[(base.f2, "B")] = ref(80)
        o = puntuar(aid)
        assert o and o["via"] == "B" and o["desglose"]["margen"]["clave"] == "mandos"
        PRECIOS[(base.f2, "B")] = ref(40)
        assert puntuar(aid) is None and _descarte(aid) == "beneficio_bajo"
    finally:
        with conn() as c:
            c.execute("update arreglos set se_hacer=%s where id='joystick_drift'", (sabe,))


def test_banderas_en_puntuar(base):
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("chollo", 150, descripcion="", imagenes=1, publicado_dias=80)
    o = puntuar(aid)
    assert {"precio_sospechoso", "pocas_fotos", "descripcion_vacia", "anuncio_viejo"} <= set(o["banderas"])
    assert o["riesgo"] == "alto"
    buena = puntuar(base.anuncio("normal", 200))
    assert buena["nota"] > o["nota"] or buena["riesgo"] == "bajo"


def test_caducar_y_reactivar(base):
    from segundea.oportunidades import puntuar, caducar
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("cad", 200)
    assert puntuar(aid)
    with conn() as c:
        c.execute("update anuncios set estado='vendido' where id=%s", (aid,))
    assert caducar() >= 1
    with conn() as c:
        assert c.execute("select estado from oportunidades where anuncio_id=%s", (aid,)).fetchone()["estado"] == "caducada"
        c.execute("update anuncios set estado='activo' where id=%s", (aid,))
    assert puntuar(aid)["estado"] == "nueva"


def test_estado_de_pau_se_respeta(base):
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("vista", 200)
    puntuar(aid)
    with conn() as c:
        c.execute("update oportunidades set estado='vista' where anuncio_id=%s", (aid,))
    PRECIOS[(base.f1, "B")] = ref(330)
    assert puntuar(aid)["estado"] == "vista"


def test_puntuar_pendientes_no_repite(base):
    from segundea.oportunidades import puntuar_pendientes
    PRECIOS[(base.f1, "B")] = ref(320)
    a1 = base.anuncio("pend1", 200)
    a2 = base.anuncio("pend2", 300)       # se descarta
    puntuar_pendientes()
    with conn() as c:
        assert c.execute("select 1 from oportunidades where anuncio_id=%s", (a1,)).fetchone()
        assert c.execute("select 1 from oportunidades_descartes where anuncio_id=%s", (a2,)).fetchone()
        t1 = c.execute("select calculada_en from oportunidades where anuncio_id=%s", (a1,)).fetchone()["calculada_en"]
    puntuar_pendientes()
    with conn() as c:
        t2 = c.execute("select calculada_en from oportunidades where anuncio_id=%s", (a1,)).fetchone()["calculada_en"]
        assert t1 == t2                                   # sin datos nuevos no se recalcula
        c.execute("update anuncios set normalizado_en=now() + interval '1 second' where id=%s", (a1,))
    puntuar_pendientes()
    with conn() as c:
        t3 = c.execute("select calculada_en from oportunidades where anuncio_id=%s", (a1,)).fetchone()["calculada_en"]
    assert t3 > t2


def test_simular(base):
    from segundea.oportunidades import simular
    PRECIOS[(base.f2, "D")] = ref(15)
    PRECIOS[(base.f2, "B")] = ref(130)
    s = simular(20, base.f2, "D", {}, arreglo_id="joystick_drift")
    assert s["A"]["envio_compra"] == 7 and s["B"]["arreglo_id"] == "joystick_drift"
    assert s["elegida"] == "B"
    assert set(s["A"]) >= {"precio_venta", "compra", "envio_compra", "envio_venta", "comision", "material",
                           "pieza", "horas", "coste_horas", "riesgo", "iva_rebu", "perdidas", "beneficio",
                           "rentabilidad", "dias_venta", "prob_14d"}
    assert simular(20, base.f2, "A")["elegida"] is None and "error" in simular(20, base.f2, "A")
    PRECIOS[(base.f2, "D")] = ref(60, n=2)
    assert simular(20, base.f2, "D")["elegida"] is None


# ───────────── márgenes por nicho (Ampliación 9/11 c) ─────────────
from segundea.oportunidades import margenes as M  # noqa: E402

MARGENES = {"consolas": {"neto_min": 30, "rent_min": 0.15, "rent_objetivo": 0.25},
            "mandos": {"neto_min": 12, "rent_min": 0.20, "rent_objetivo": 0.35, "solo_con_arreglo": True},
            "moviles": {"neto_min": 35, "rent_min": 0.12, "rent_objetivo": 0.20},
            "lego_precintado": {"neto_min": 25, "rent_min": 0.30, "rent_objetivo": 0.60},
            "_defecto": {"neto_min": 30, "rent_min": 0.20, "rent_objetivo": 0.25}}


def test_resolver_respaldos():
    g = {"beneficio_min": 40, "beneficio_min_arreglo": 60, "rentabilidad_min": 0.3}
    m = M.resolver(MARGENES, g, "consolas", "mandos")
    assert m["clave"] == "mandos" and m["neto_min"] == 12 and m["solo_con_arreglo"] and m["neto_min_arreglo"] == 12
    m = M.resolver(MARGENES, g, "consolas", None)
    assert (m["neto_min"], m["rent_min"], m["neto_min_arreglo"]) == (30, 0.15, 50)   # +20 del arreglo
    m = M.resolver(MARGENES, g, "lego", None)                                        # sin entrada: _defecto
    assert m["clave"] == "_defecto" and m["neto_min"] == 30
    m = M.resolver(MARGENES, g, "lego", "lego_precintado")
    assert m["rent_objetivo"] == 0.60 and m["neto_min"] == 25
    m = M.resolver({}, g, "consolas", None)                                          # sin ajuste: globales
    assert m["clave"] == "global" and (m["neto_min"], m["rent_min"]) == (40, 0.3) and m["rent_objetivo"] >= 0.3
    m = M.resolver({"moviles": {"neto_min": 35}}, g, "moviles", None)                # campo suelto: el resto global
    assert m["neto_min"] == 35 and m["rent_min"] == 0.3


def test_subnichos():
    assert M.subnicho_de({"modelo": "dualsense", "nicho": "consolas"}, "consolas", "B", {}) == "mandos"
    assert M.subnicho_de({"modelo": "joy-con-2", "nicho": "consolas"}, "consolas", "B", {}) == "mandos"
    assert M.subnicho_de({"modelo": "ps5", "nicho": "consolas"}, "consolas", "B", {}) is None
    assert M.subnicho_de({"modelo": "ipad-pro-11", "nicho": "moviles"}, "moviles", "B", {}) == "tablets"
    assert M.subnicho_de({"modelo": "75192", "nicho": "lego"}, "lego", "A", {}) == "lego_precintado"
    assert M.subnicho_de({"modelo": "75192", "nicho": "lego"}, "lego", "A", {"montado": True}) is None
    assert M.subnicho_de({"modelo": "75192", "nicho": "lego"}, "lego", "B", {}) is None


def test_margen_de_en_base(base):
    from segundea.oportunidades import margen_de
    assert margen_de(base.f2, "B")["clave"] == "mandos"
    assert margen_de(base.f5, "B")["clave"] == "tablets"
    assert margen_de(base.f4, "A")["clave"] == "lego_precintado"
    assert margen_de(base.f4, "B")["clave"] == "lego"
    assert margen_de("moviles")["neto_min"] == 35
    assert margen_de("nicho_inventado")["clave"] == "_defecto"
    assert margen_de(None)["clave"] == "_defecto"


def test_minimo_para_neto():
    p = M.minimo_para_neto(211.5, 205, 30)
    neto = lambda x: x - 211.5 - 21 / 121 * (x - 205)  # noqa: E731
    assert neto(p) >= 30 and neto(p - 1) < 30
    assert M.minimo_para_neto(100, 100, 10, iva=False) == 110
    assert M.minimo_para_neto(100, 100, 10, iva=False, comision_pct=0.1, envio_venta=2) == 125   # 0.9P−102 ≥ 10


def test_apertura_objetivo():
    a, d = K.apertura_objetivo(pedido=200, maximo=230, objetivo=120, dias_publicado=2, descuento_viejo=0.22)
    assert (a, d) == (170, 0.15)                                    # objetivo muy bajo: tope 15 %
    a, _ = K.apertura_objetivo(pedido=200, maximo=230, objetivo=120, dias_publicado=40, descuento_viejo=0.22)
    assert a == 160                                                 # viejo: hasta 22 % (156, redondeado hacia arriba)
    a, _ = K.apertura_objetivo(pedido=200, maximo=230, objetivo=176, dias_publicado=2, descuento_viejo=0.18)
    assert a == 175                                                 # apunta al objetivo
    a, _ = K.apertura_objetivo(pedido=200, maximo=230, objetivo=260, dias_publicado=2, descuento_viejo=0.18)
    assert a == 180                                                 # ya nos sirve: se pide un 8 %
    a, _ = K.apertura_objetivo(pedido=200, maximo=160, objetivo=120, dias_publicado=2, descuento_viejo=0.18)
    assert a == 160                                                 # nunca por encima del máximo
    a, _ = K.apertura_objetivo(pedido=33, maximo=40, objetivo=None, dias_publicado=None, descuento_viejo=0.18)
    assert a >= 33 * 0.85


def test_margenes_por_nicho_en_puntuar(base):
    from segundea.oportunidades import puntuar
    # móviles: neto_min 35 y rent_min 12 %
    PRECIOS[(base.f3, "B")] = ref(250)
    o = puntuar(base.anuncio("movil", 175, ficha=base.f3, nicho="moviles"))
    assert o and o["desglose"]["margen"]["clave"] == "moviles"
    d = o["desglose"]["A"]
    # máximo = lo que aún deja 35 € y 12 %; con más ya no
    from segundea.oportunidades.puntuar import cargar_ajustes
    aj = cargar_ajustes()
    calc = lambda x: K.desglose_via(precio_venta=d["precio_venta"], compra=x, nicho="moviles", aj=aj,  # noqa: E731
                                    mano=True, ref=ref(250))
    assert calc(o["maximo"])["beneficio"] >= 35 and calc(o["maximo"] + 1)["beneficio"] < 35
    aid = base.anuncio("movil_justo", 195, ficha=base.f3, nicho="moviles")      # deja < 35 €
    assert puntuar(aid) is None and _descarte(aid) == "beneficio_bajo"
    # mando bueno, sin arreglo: subnicho «solo con arreglo» ⇒ fuera
    PRECIOS[(base.f2, "B")] = ref(60)
    aid = base.anuncio("mando_ok", 15, ficha=base.f2, descripcion="Mando DualSense perfecto, poco uso, con cable")
    assert puntuar(aid) is None and _descarte(aid) == "solo_con_arreglo"
    # lego precintado: rent_min 30 %
    PRECIOS[(base.f4, "A")] = ref(700)
    aid = base.anuncio("lego_prec", 560, ficha=base.f4, grado="A", nicho="lego")
    assert puntuar(aid) is None                                    # > tope 400 de todas formas
    PRECIOS[(base.f4, "A")] = ref(380)
    aid = base.anuncio("lego_prec2", 280, ficha=base.f4, grado="A", nicho="lego")
    assert puntuar(aid) is None and _descarte(aid) == "rentabilidad_baja"   # ~23 %: vale en lego usado, no en precintado (30 %)
    PRECIOS[(base.f4, "B")] = ref(380)
    o = puntuar(base.anuncio("lego_usado", 280, ficha=base.f4, grado="B", nicho="lego"))   # ~23 % ≥ 20 % de lego
    assert o and o["desglose"]["margen"]["clave"] == "lego"


# ───────────── auditoría 12/11: precio conservador, confianza baja y el propio anuncio ─────────────

def test_precio_venta_conservador_entre_p40_y_mediana():
    from segundea.oportunidades.puntuar import precio_venta_conservador as pvc
    r = {**ref(500), "p40": 460}
    assert pvc(r, "alta") == (480, "media_p40_mediana")     # alta: punto medio
    assert pvc(r, "media") == (460, "p40")                  # media/baja: p40
    assert pvc(r, "baja") == (460, "p40")
    assert pvc(ref(500), "alta") == (500, "mediana")        # sin p40 (dato antiguo): la mediana
    assert pvc({**ref(500), "p40": 520}, "media")[0] == 500  # nunca por encima de la mediana


def test_puntuar_vende_a_precio_conservador(base):
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = {**ref(320), "p40": 300, "fuente": "ventas"}
    o = puntuar(base.anuncio("conservador", 200))
    # 13/11 (Pau): con ventas reales detrás se vende a la mediana (el p40 salía ~14 % bajo en el laboratorio)
    assert o["desglose"]["A"]["precio_venta"] == 320 and o["precio_venta"] == 320
    assert o["desglose"]["A"]["regla_precio_venta"] == "mediana_ventas"
    PRECIOS[(base.f1, "B")] = {**ref(320, conf="media"), "p40": 300, "fuente": "ventas"}
    o = puntuar(base.anuncio("conservador2", 200))
    assert o["precio_venta"] == 320 and "confianza_media" in o["banderas"]
    # sin ventas detrás (lo que se pide) sigue el p40
    PRECIOS[(base.f1, "B")] = {**ref(320, conf="media"), "p40": 300, "fuente": "mixto"}
    assert puntuar(base.anuncio("conservador3", 200))["precio_venta"] == 300


def test_solo_pedidos_confianza_baja_se_ensena_pero_no_se_recomienda(base):
    """Precio sacado de anuncios en venta (mercado lo marca «baja»): oportunidad orientativa, con bandera
    'confianza_baja', nota baja y sin recomendación de compra; con < 5 comparables ni eso."""
    from segundea.oportunidades import puntuar, simular
    PRECIOS[(base.f1, "B")] = {**ref(400, conf="baja", n=30), "p40": 380, "fuente": "pedidos"}
    o = puntuar(base.anuncio("solo_pedidos", 200))
    assert o is not None
    assert "confianza_baja" in o["banderas"] and "sin_ventas_reales" in o["banderas"]
    assert o["nota"] <= 40 and o["desglose"]["recomendar_compra"] is False
    assert o["precio_venta"] == 380                              # baja ⇒ p40
    s = simular(200, base.f1, "B")
    assert s["elegida"] is None and "no se recomienda" in s["aviso"]


def test_el_propio_anuncio_no_es_su_comparable(base):
    from segundea.oportunidades import puntuar
    aid = base.anuncio("propio", 200)
    PRECIOS[(base.f1, "B")] = {**ref(320), "comparables": [aid, "wallapop:otro"]}
    SIN_PROPIO[(base.f1, "B")] = {**ref(300), "comparables": ["wallapop:otro"]}
    o = puntuar(aid)
    assert LLAMADAS_EXCLUIR and LLAMADAS_EXCLUIR[0] == [aid]
    assert o["desglose"]["precio_ref"]["precio"] == 300 and o["precio_venta"] == 300
    # si no está entre los comparables, no se pide nada especial
    LLAMADAS_EXCLUIR.clear()
    PRECIOS[(base.f1, "B")] = {**ref(320), "comparables": ["wallapop:otro"]}
    otra = puntuar(base.anuncio("de_otro", 200))
    assert not LLAMADAS_EXCLUIR and otra["desglose"]["precio_ref"]["precio"] == 320


def test_no_enciende_necesita_palabra_entera():
    """«bueno funciona», «ajeno funciona», «Xbox uno carga» no son «no funciona/no carga»."""
    assert K.problemas_en_texto("Mando de Xbox uno carga bien y funciona") == []
    assert K.problemas_en_texto("Anuncio ajeno Funciona perfecta") == []
    assert K.problemas_en_texto("La consola no enciende") == ["no_enciende"]


def test_lejos_sin_envio_sale_con_bandera(base):
    """Lejos y sin envío: sale marcado, SIN envío de compra ficticio y con el coste de ir a buscarlo
    (auditoría 12/11: se sumaban 5–7 € de envío como si el vendedor enviara)."""
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(400)
    o = puntuar(base.anuncio("lejos_vic", 230, lat=41.93, lon=2.25, envio=False))     # Vic, ~60 km
    assert o is not None and "lejos_sin_envio" in o["banderas"]
    a = o["desglose"]["A"]
    assert a["envio_compra"] == 0 and a["sin_envio"] is True
    assert 40 < a["desplazamiento"] < 70 and a["desplazamiento_km"] > 140      # ida y vuelta por carretera
    assert o["costes"] >= a["desplazamiento"]
    # Madrid sin envío: ir a buscarlo (~1.250 km) se come el margen ⇒ descartada, con el desplazamiento en el detalle
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("lejos", 200, lat=40.41, lon=-3.70, envio=False)
    assert puntuar(aid) is None and _descarte(aid) == "beneficio_bajo"
    with conn() as c:
        det = c.execute("select detalle from oportunidades_descartes where anuncio_id=%s", (aid,)).fetchone()["detalle"]
    assert det["desplazamiento"] > 300


# ───────────── auditoría de las 85 oportunidades visibles (12/11) ─────────────
TEXTO_IPHONE16 = ("iPhone 16 Pro Max en color dorado, con un acabado estilizado y elegante.\n\n- 256GB de almacenamiento.\n"
                  "- Incluye caja original.")


def test_zonas_fuera_de_la_peninsula():
    assert K.zona_de("35002") == "canarias" and K.zona_de("38001") == "canarias"
    assert K.zona_de("07005") == "baleares" and K.zona_de("51001") == "ceuta_melilla" and K.zona_de("52006") == "ceuta_melilla"
    assert K.zona_de("08001") is None and K.zona_de("3880-259") is None and K.zona_de(None) is None   # Portugal no

    def b(cp):
        return K.banderas_de(anuncio={"precio": 250, "titulo": "x", "descripcion": "y" * 30, "imagenes": [1, 2, 3],
                                      "lat": 40, "lon": -8, "cp": cp}, precio_mercado=300, confianza="alta", via="A",
                             se_hacer=None, dias_publicado=1, iguales_vendedor=0, dias_vendedor=None)
    assert b("3880-259") == [] and b("07005") == ["fuera_peninsula", "baleares"]
    assert b("51001") == ["fuera_peninsula", "ceuta_melilla"]


def test_desglose_islas_y_desplazamiento():
    base = K.desglose_via(precio_venta=300, compra=200, nicho="consolas", aj=AJ, mano=False, ref=ref(300))
    bal = K.desglose_via(precio_venta=300, compra=200, nicho="consolas", aj=AJ, mano=False, ref=ref(300), zona="baleares")
    can = K.desglose_via(precio_venta=300, compra=200, nicho="consolas", aj=AJ, mano=False, ref=ref(300), zona="canarias")
    assert bal["envio_compra"] == 15 and "aduana" not in bal
    assert can["envio_compra"] == 22 and can["aduana"] == round(0.21 * 200 + 15, 2)
    assert can["beneficio"] == round(base["beneficio"] - 15 - can["aduana"], 2)
    assert K.costes_de(can) == round(K.costes_de(base) + 15 + can["aduana"], 2)
    # sin envío y lejos: nada de envío ficticio; ir a buscarlo
    lejos = K.desglose_via(precio_venta=300, compra=200, nicho="consolas", aj=AJ, mano=False, ref=ref(300),
                           desplazamiento_km=100)
    assert lejos["envio_compra"] == 0 and lejos["desplazamiento"] == round(250 * 0.20 + 250 / 80 * 12, 2)
    assert lejos["beneficio"] == round(base["beneficio"] + 7 + base["proteccion"] - lejos["desplazamiento"], 2)


def test_motivos_estafa_puros():
    iphone = {"precio": 520, "imagenes": ["x"]}
    assert "una_foto_y_barato" in K.motivos_estafa(anuncio=iphone, precio_mercado=635)
    assert "texto_repetido_otras_cuentas" in K.motivos_estafa(anuncio=iphone, precio_mercado=None, gemelos=3)
    # iPhone 18 Pro Max «nuevo» a 800 € con una foto (mercado 1.455 €)
    assert K.motivos_estafa(anuncio={"precio": 800, "imagenes": ["x"]}, precio_mercado=1455)
    # buen anuncio: 5 fotos, precio normal, cuenta normal
    assert K.motivos_estafa(anuncio={"precio": 520, "imagenes": [1, 2, 3, 4, 5]}, precio_mercado=600) == []
    # plantilla de Wallapop repetida en OTRO anuncio pero con muchas fotos: no basta
    assert K.motivos_estafa(anuncio={"precio": 180, "imagenes": [1, 2, 3, 4]}, precio_mercado=200, gemelos=1) == []


def _fijar(aid, **campos):
    with conn() as c:
        for k, v in campos.items():
            c.execute(f"update anuncios set {k}=%s where id=%s", (v, aid))


def test_estafa_mismo_texto_en_varias_cuentas(base):
    """e65qx8krrm6o, vjrenq5y08zk, nz08n4onvd6o: mismo texto, 1 foto, cuentas distintas en 25 min."""
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f3, "A")] = ref(480)          # (tope_articulo 400 en la base de pruebas: cifras a escala)
    ids = [base.anuncio(f"iph16_{i}", 350 + 5 * i, ficha=base.f3, grado="A", descripcion=TEXTO_IPHONE16, imagenes=1,
                        vendedor=f"timo{i}xxxxxx", nicho="moviles") for i in range(3)]
    o = puntuar(ids[0])
    assert o is not None and "sospecha_estafa" in o["banderas"] and "texto_repetido_otras_cuentas" in o["banderas"]
    assert o["riesgo"] == "alto" and o["nota"] <= K.NOTA_MAX_NO_FIABLE
    assert o["desglose"]["recomendar_compra"] is False and len(o["desglose"]["estafa"]["gemelos"]) == 2


def test_estafa_solo_envio_por_inpost(base):
    """p618p4mrn5z5: PS5 Pro «‼️ Envíos solamente por INPOST»."""
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    o = puntuar(base.anuncio("inpost", 200, descripcion="‼️ Envíos solamente por INPOST\nEstá usada 2 veces esta a "
                                                        "estrenar nuevamente.", vendedor="vend_inpost"))
    assert "envio_fuera_wallapop" in o["banderas"] and "sospecha_estafa" in o["banderas"] and o["riesgo"] == "alto"


def test_estafa_cuentas_de_id_casi_consecutivo(base):
    """nzxe1482n562 y p618p4mrn5z5: vendedores p61o10rx3dj5 / p61o10rpmdj5 (altas en tanda)."""
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(420)
    for i, v in enumerate(("p61o10rpmdj5", "p61o10rgy7j5")):
        base.anuncio(f"racimo_otro{i}", 100, descripcion=f"Otra cosa distinta número {i} sin relación", vendedor=v,
                     ficha=base.f2)
    o = puntuar(base.anuncio("racimo", 300, imagenes=2, vendedor="p61o10rx3dj5"))
    assert o is not None and "cuenta_reciente" in o["banderas"] and "sospecha_estafa" in o["banderas"]
    # la misma oferta de una cuenta normal con 2 fotos no es sospechosa
    normal = puntuar(base.anuncio("no_racimo", 300, imagenes=2, vendedor="zz9yy8xx7ww6",
                                  descripcion="PS5 digital con un mando, comprada en 2023, la entrego reseteada"))
    assert "sospecha_estafa" not in normal["banderas"]


def test_comparables_sin_el_mismo_vendedor_ni_copias(base):
    """pzpkl2qeg4j3 / x6qq5m8y2y6y (mismo vendedor) y dos Steam Deck de Las Palmas que se usaban mutuamente."""
    from segundea.oportunidades import puntuar
    desc = "Consola portátil Steam Deck OLED con diseño estilizado y compacto. Incluye funda, cargador y caja original."
    otro = base.anuncio("sd_otro", 329, descripcion=desc, vendedor="xzo8kkdl9769", publicado_dias=4)
    mismo = base.anuncio("sd_mismo", 310, descripcion="Steam Deck OLED, la otra que tengo", vendedor="08z8kxdpklz3")
    aid = base.anuncio("sd", 250, descripcion=desc, vendedor="08z8kxdpklz3")
    _fijar(otro, cp="35002")
    _fijar(aid, cp="35002")
    PRECIOS[(base.f1, "B")] = {**ref(320), "comparables": [otro, mismo, "wallapop:ajeno"]}
    o = puntuar(aid)
    assert LLAMADAS_EXCLUIR and set(LLAMADAS_EXCLUIR[0]) == {otro, mismo}
    assert {otro, mismo} <= set(o["desglose"]["comparables_excluidos"])


def test_no_fiables_por_normalizar(base):
    """v6gpd0e17l6e (título Pixel 8a, descripción Pixel 7a) y p618pvvdn5z5 (Switch que «necesita unos mandos»)."""
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    for prob in ("modelo_dudoso", "incompleto"):
        o = puntuar(base.anuncio(f"nf_{prob}", 200, problemas=[prob], vendedor=f"vend_{prob}"))
        assert o is not None and prob in o["banderas"] and o["riesgo"] == "alto"
        assert o["nota"] <= K.NOTA_MAX_NO_FIABLE and o["desglose"]["recomendar_compra"] is False


@pytest.mark.parametrize("problema", ["tienda", "averia", "no_es_producto"])
def test_tiendas_y_averias_se_descartan(base, problema):
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio(f"desc_{problema}", 200, problemas=[problema])
    assert puntuar(aid) is None and _descarte(aid) == f"problema:{problema}"


def test_canarias_con_envio_paga_extra_y_aduana(base):
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(500)
    aid = base.anuncio("canarias", 250, lat=28.1, lon=-15.4, vendedor="vend_canarias")
    _fijar(aid, cp="35002")
    o = puntuar(aid)
    assert o is not None and {"fuera_peninsula", "canarias"} <= set(o["banderas"])
    assert o["desglose"]["A"]["aduana"] > 50 and o["desglose"]["A"]["envio_compra"] >= 7 + 15
    # Portugal (CP «3880-259»): no es Canarias
    pt = base.anuncio("portugal", 250, lat=40.8, lon=-8.6, vendedor="vend_pt")
    _fijar(pt, cp="3880-259")
    o = puntuar(pt)
    assert o is None or "fuera_peninsula" not in o["banderas"]


def test_extras_no_suben_por_encima_de_la_mediana_sin_ventas():
    from segundea.oportunidades.puntuar import precio_venta_conservador
    ref = {"precio": 505, "p40": 500, "fuente": "pedidos", "ajustes_aplicados": {"extra:caja": 20.0, "extra:juegos": 40.0}}
    v, _ = precio_venta_conservador(ref, "baja")
    assert v <= 445
    # con ventas reales detrás los extras sí cuentan
    ref["fuente"] = "ventas"
    assert precio_venta_conservador(ref, "media")[0] == 505     # con ventas reales: la mediana (13/11)


# ───────────── 13/11 (2.ª revisión de los 39 «fiables») ─────────────
def _banderas_texto(desc, titulo="iPhone 15 128GB"):
    return K.banderas_de(anuncio={"precio": 250, "titulo": titulo, "descripcion": desc, "imagenes": [1, 2, 3],
                                  "lat": 41, "lon": 2}, precio_mercado=300, confianza="alta", via="A", se_hacer=None,
                         dias_publicado=1, iguales_vendedor=0, dias_vendedor=None)


@pytest.mark.parametrize("desc", [
    "- Mando J-C PAD adicional en su caja.\nNo sé si van.\nEvidente marcas de uso.",      # 4z48w19l3ljy
    "Funciona todo, la batería a veces se apaga sola",
    "Se abrió para limpiar el ventilador y cambiar la pasta",
])
def test_revisar_descripcion_riesgo_medio_y_fuera_de_fiables(desc):
    b = _banderas_texto(desc)
    assert "revisar_descripcion" in b and K.riesgo_de(b) in ("medio", "alto")
    assert "revisar_descripcion" in K.BANDERAS_FUERA_DE_FIABLES


@pytest.mark.parametrize("desc", [
    "Sin roturas, sin golpes, batería 100 %, nunca reparado. Con caja y factura",
    "Original sin detalles ni caídas, NUNCA se ha caído. Desvinculado de iCloud.",
])
def test_revisar_descripcion_no_salta_en_frases_positivas(desc):
    assert "revisar_descripcion" not in _banderas_texto(desc)


def test_pieza_no_original_no_es_fiable():
    b = _banderas_texto("-Salud batería 80%\n-La pantalla no es la original")      # nz08n4lmvv6o
    assert "pieza_no_original" in b and "pieza_no_original" in K.BANDERAS_FUERA_DE_FIABLES


def test_cristal_roto_excluye():
    assert "cristal_roto" in K.PROBLEMAS_EXCLUIDOS
    assert K.problema_excluyente(["cristal_roto"], "") == "cristal_roto"


def test_fuera_de_fiables_incluye_cuenta_reciente_y_pago_fuera():
    for b in ("cuenta_reciente", "pago_fuera", "envio_fuera_wallapop", "sospecha_estafa", "modelo_dudoso", "incompleto"):
        assert b in K.BANDERAS_FUERA_DE_FIABLES


def test_demasiado_bueno_en_lo_caro_no_es_fiable():
    from segundea.oportunidades.calculo import BANDERAS_FUERA_DE_FIABLES, banderas_de
    a = {"precio": 780, "titulo": "iPhone 17 Pro Max", "descripcion": "Incluye caja original.", "imagenes": [1, 2, 3]}
    b = banderas_de(anuncio=a, precio_mercado=1010, confianza="media", via="A", se_hacer=None, dias_publicado=0.1,
                    iguales_vendedor=1, dias_vendedor=None)
    assert "demasiado_bueno" in b and "demasiado_bueno" in BANDERAS_FUERA_DE_FIABLES
    # barato (< 300 €) o rebaja normal: no
    a2 = {**a, "precio": 160}
    assert "demasiado_bueno" not in banderas_de(anuncio=a2, precio_mercado=198, confianza="media", via="A", se_hacer=None,
                                                dias_publicado=1, iguales_vendedor=1, dias_vendedor=None)
    a3 = {**a, "precio": 900}
    assert "demasiado_bueno" not in banderas_de(anuncio=a3, precio_mercado=1010, confianza="media", via="A", se_hacer=None,
                                                dias_publicado=1, iguales_vendedor=1, dias_vendedor=None)


def test_beneficio_ofertando_y_coste_con_envio(base):
    """13/11 (Pau): el beneficio que manda es el de comprar a la oferta sugerida; el de pagar lo pedido queda
    como peor caso. Y el coste de compra incluye envío y protección Wallapop."""
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    o = puntuar(base.anuncio("ofertando", 200, lat=40.41, lon=-3.70, envio=True))   # lejos ⇒ compra con envío
    of, peor = o["desglose"]["ofertando"], o["desglose"]["peor_caso"]
    assert of["compra"] <= 200 and o["beneficio"] == of["beneficio"] >= peor["beneficio"]
    assert peor["coste_total"] == round(200 + o["desglose"]["A"]["envio_compra"] + o["desglose"]["A"]["proteccion"], 2)
    assert o["desglose"]["A"]["proteccion"] == 16.0          # 8 % de 200


def test_tiempo_de_venta_provisional_minimo_7_dias(base):
    """13/11 (Pau): con < 30 días siguiendo el nicho el tiempo de venta es optimista ⇒ mínimo 7 días, provisional."""
    from segundea.oportunidades import puntuar
    import importlib
    importlib.import_module("segundea.oportunidades.puntuar")._seguimiento_cache.clear()
    PRECIOS[(base.f1, "B")] = {**ref(320), "dias_mediana": 0.4}
    o = puntuar(base.anuncio("rapidisimo", 200))
    assert o["dias_venta"] >= 7 and o["desglose"]["dias_provisional"] is True
    assert o["desglose"]["tiempo_venta"]["metodo"] == "curva"     # sin modelo de supervivencia: parche antiguo


def _params_tiempos(a=1.6, se=0.1, eventos=40.0, horizonte=30.0, ref_precio=320.0):
    return {"a": a, "se": se, "b": 2.5, "s": 1.0, "ref_precio": ref_precio, "eventos": eventos, "n": 200,
            "nivel": "ficha_grado", "eventos_nivel": eventos, "horizonte": horizonte}


def test_tiempo_de_venta_por_supervivencia(base):
    """13/11: con modelo de supervivencia manda su mediana (sin el mínimo de 7 días) y, con muchos eventos y la
    mediana dentro de lo observado, no es provisional."""
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = {**ref(320), "dias_mediana": 0.4}
    TIEMPOS[(base.f1, "B")] = _params_tiempos()
    o = puntuar(base.anuncio("superv", 200))
    tv = o["desglose"]["tiempo_venta"]
    assert tv["metodo"] == "supervivencia" and tv["limite_inferior"] is False
    assert o["dias_venta"] == tv["mediana"] < 7 and o["desglose"]["dias_provisional"] is False
    assert 0 < o["prob_14d"] < 1 and tv["intervalo_p14"][0] <= o["prob_14d"] <= tv["intervalo_p14"][1]


def test_tiempo_de_venta_limite_inferior_y_pocos_eventos(base):
    """Mediana más allá de lo observado ⇒ «más de X días» (X = horizonte) y provisional; pocos eventos ⇒ provisional."""
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    TIEMPOS[(base.f1, "B")] = _params_tiempos(a=3.5, horizonte=6.0)
    o = puntuar(base.anuncio("lento", 200))
    tv = o["desglose"]["tiempo_venta"]
    assert tv["limite_inferior"] is True and tv["mediana"] is None and tv["mas_de"] == 6.0
    assert o["dias_venta"] == 6.0 and o["desglose"]["dias_provisional"] is True
    TIEMPOS[(base.f1, "B")] = _params_tiempos(eventos=4.0)
    o = puntuar(base.anuncio("pocos", 200))
    assert o["desglose"]["tiempo_venta"]["limite_inferior"] is False and o["desglose"]["dias_provisional"] is True


def test_tiempo_de_puro_mas_caro_tarda_mas():
    r = {**ref(300), "tiempos": _params_tiempos(ref_precio=300)}
    barato, caro = K.tiempo_de(r, 270), K.tiempo_de(r, 330)
    assert barato["mediana"] < caro["mediana"] and barato["prob_14d"] > caro["prob_14d"]
    assert K.prob_14d_de(r, 270) == (barato["dias"], barato["prob_14d"])


def test_caro_por_debajo_del_70_es_precio_sospechoso():
    from segundea.oportunidades.calculo import banderas_de
    a = {"precio": 600, "titulo": "iPhone 17 pro max color naranja", "descripcion": "Incluye caja original.", "imagenes": [1, 2, 3, 4]}
    b = banderas_de(anuncio=a, precio_mercado=1000, confianza="media", via="A", se_hacer=None, dias_publicado=0.1,
                    iguales_vendedor=1, dias_vendedor=None)
    assert "precio_sospechoso" in b
    # barato: la regla del 70 % no aplica (solo la del 55 %)
    a2 = {**a, "precio": 130}
    assert "precio_sospechoso" not in banderas_de(anuncio=a2, precio_mercado=198, confianza="media", via="A",
                                                  se_hacer=None, dias_publicado=1, iguales_vendedor=1, dias_vendedor=None)


# ───────────── reputación del vendedor (13/11) ─────────────
def test_banderas_vendedor_puras():
    assert K.banderas_vendedor(None) == ["vendedor_sin_datos"]
    assert K.banderas_vendedor({"valoraciones": None}) == ["vendedor_sin_datos"]
    assert K.banderas_vendedor({"valoraciones": 0, "vendidos": 0, "nota": 0}) == ["vendedor_sin_valoraciones"]
    assert K.banderas_vendedor({"valoraciones": 0, "vendidos": 2, "nota": 0}) == ["vendedor_pocas_valoraciones"]
    assert K.banderas_vendedor({"valoraciones": 2, "vendidos": 5, "nota": 5}) == ["vendedor_pocas_valoraciones"]
    assert K.banderas_vendedor({"valoraciones": 3, "vendidos": 5, "nota": 5}) == []
    assert K.banderas_vendedor({"valoraciones": 30, "vendidos": 5, "nota": 5, "denuncias": 2}) == ["vendedor_denunciado"]
    for b in ("vendedor_sin_valoraciones", "vendedor_sin_datos"):
        assert b in K.BANDERAS_FUERA_DE_FIABLES
    assert "vendedor_pocas_valoraciones" not in K.BANDERAS_FUERA_DE_FIABLES
    assert K.riesgo_de(["vendedor_sin_valoraciones"]) == "medio"
    assert K.riesgo_de(["vendedor_sin_datos"]) == "bajo"
    assert K.buena_reputacion({"valoraciones": 10, "nota": 4.5, "vendidos": 3})
    assert not K.buena_reputacion({"valoraciones": 9, "nota": 5, "vendidos": 3})
    assert not K.buena_reputacion({"valoraciones": 40, "nota": 4.4, "vendidos": 3})
    assert not K.buena_reputacion({"valoraciones": 40, "nota": 5, "vendidos": 3, "denuncias": 1})
    assert K.vendedor_resumen({"valoraciones": 23, "nota": 4.8, "vendidos": 15, "denuncias": None}) == \
        {"valoraciones": 23, "nota": 4.8, "vendidos": 15, "denuncias": 0}
    an = {"precio": 250, "titulo": "PS5", "descripcion": "Perfecta, con caja y ticket", "imagenes": [1, 2, 3],
          "lat": 41.4}
    kw = dict(anuncio=an, precio_mercado=300, confianza="alta", via="A", se_hacer=None, dias_publicado=1,
              iguales_vendedor=0, dias_vendedor=None)
    assert not any(b.startswith("vendedor_") for b in K.banderas_de(**kw))        # sin pasar vendedor: no se mira
    assert "vendedor_sin_datos" in K.banderas_de(**kw, vendedor=None)


def _vendedor(vid, valoraciones, nota, vendidos, denuncias=0):
    with conn() as c:
        c.execute("""insert into vendedores (id, valoraciones, nota, vendidos, denuncias) values (%s,%s,%s,%s,%s)
                     on conflict (id) do update set valoraciones=excluded.valoraciones, nota=excluded.nota,
                       vendidos=excluded.vendidos, denuncias=excluded.denuncias, actualizado_en=now()""",
                  (vid, valoraciones, nota, vendidos, denuncias))


def test_reputacion_en_puntuar(base):
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = {**ref(320), "fuente": "ventas"}     # con ventas reales: sin el tope de 49
    with conn() as c:
        c.execute("delete from vendedores where id like 'pv_%'")
    try:
        sin = puntuar(base.anuncio("vend_sin_datos", 220, descripcion="Consola guardada en su caja, la vendo porque ya no juego nada.", vendedor="pv_0"))
        assert "vendedor_sin_datos" in sin["banderas"] and sin["desglose"]["vendedor"] is None
        _vendedor("pv_1", 0, 0, 0)
        nuevo = puntuar(base.anuncio("vend_nuevo", 220, descripcion="Me la regalaron y apenas la he usado, va como el primer día.", vendedor="pv_1"))
        assert "vendedor_sin_valoraciones" in nuevo["banderas"] and nuevo["riesgo"] in ("medio", "alto")
        assert nuevo["desglose"]["vendedor"] == {"valoraciones": 0, "nota": 0.0, "vendidos": 0, "denuncias": 0}
        _vendedor("pv_2", 23, 4.8, 15)
        bueno = puntuar(base.anuncio("vend_bueno", 220, descripcion="Impecable, siempre con funda; incluye ticket de compra de la tienda.", vendedor="pv_2"))
        assert not any(b.startswith("vendedor_") for b in bueno["banderas"])
        assert bueno["desglose"]["bono_reputacion"] == K.BONO_REPUTACION
        assert bueno["nota"] > sin["nota"] > nuevo["nota"]
        assert bueno["desglose"]["vendedor"]["valoraciones"] == 23
    finally:
        with conn() as c:
            c.execute("delete from vendedores where id like 'pv_%'")


def test_datos_nuevos_del_vendedor_repuntuan(base):
    from segundea.oportunidades import puntuar
    from segundea.oportunidades.puntuar import SQL_PENDIENTES
    PRECIOS[(base.f1, "B")] = ref(320)
    with conn() as c:
        c.execute("delete from vendedores where id = 'pv_9'")
    aid = base.anuncio("vend_repuntuar", 220, vendedor="pv_9")
    try:
        assert "vendedor_sin_datos" in puntuar(aid)["banderas"]
        with conn() as c:
            assert aid not in [r["id"] for r in c.execute(SQL_PENDIENTES, (100000,)).fetchall()]
        _vendedor("pv_9", 0, 0, 0)
        with conn() as c:
            assert aid in [r["id"] for r in c.execute(SQL_PENDIENTES, (100000,)).fetchall()]
        assert "vendedor_sin_valoraciones" in puntuar(aid)["banderas"]
    finally:
        with conn() as c:
            c.execute("delete from vendedores where id = 'pv_9'")


def test_al_ser_chollo_se_revisa_en_15_minutos(base):
    """14/11: el anuncio de una oportunidad no puede esperar a su revisión de 12 h."""
    from segundea.db import conn
    from segundea.oportunidades import puntuar
    PRECIOS[(base.f1, "B")] = ref(320)
    aid = base.anuncio("pronto", 200)
    with conn() as c:
        c.execute("update anuncios set proxima_revision = now() + interval '12 hours' where id=%s", (aid,))
    assert puntuar(aid) is not None
    with conn() as c:
        r = c.execute("select proxima_revision <= now() + interval '16 minutes' as ok from anuncios where id=%s", (aid,)).fetchone()
    assert r["ok"]
