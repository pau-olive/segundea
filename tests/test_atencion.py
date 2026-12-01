"""Atención a compradores contra la base de pruebas (DATABASE_URL = segundea_atencion_test): conversaciones
simuladas, procesar() con el formato del canal, envío según el modo y la API /api/atencion.

Solo toca sus filas: ficha 'pruebaatencion|*', anuncios 'at:*', su stock y sus conversaciones/avisos."""
import json
import random
import types
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from segundea import config
from segundea.atencion import ia, nucleo, procesar, responder
from segundea.db import conn, poner_ajuste
from segundea.negociador import ritmo

TOKEN = "token-atencion-789"
H = {"Authorization": f"Bearer {TOKEN}"}
MEDIODIA = datetime(2026, 11, 9, 12, 0, tzinfo=ritmo.ESPANA)
MARGENES = {"consolas": {"neto_min": 30, "rent_min": 0.15, "rent_objetivo": 0.25},
            "moviles": {"neto_min": 35, "rent_min": 0.12, "rent_objetivo": 0.20},
            "_defecto": {"neto_min": 30, "rent_min": 0.20, "rent_objetivo": 0.25}}


def _base() -> str:
    return config.DATABASE_URL.rsplit("/", 1)[-1].split("?")[0]


def _limpiar():
    with conn() as c:
        ids = [r["id"] for r in c.execute("select id from stock where anuncio_id like 'at:%%'").fetchall()]
        c.execute("delete from avisos where (datos->>'stock_id')::int = any(%s)", (ids,))
        c.execute("delete from conversaciones_venta where stock_id = any(%s)", (ids,))
        c.execute("delete from stock where id = any(%s)", (ids,))
        c.execute("delete from anuncios where id like 'at:%%'")
        c.execute("delete from fichas where clave like 'pruebaatencion|%%'")


@pytest.fixture(scope="module", autouse=True)
def base():
    if not _base().startswith("segundea_atencion"):
        pytest.exit(f"solo contra segundea_atencion*, no contra «{_base()}»")
    from segundea import migrar
    migrar.main([])
    with conn() as c:
        antes = {r["clave"]: r["valor"] for r in c.execute(
            "select clave, valor from ajustes where clave in ('margenes','negociador_modo','zona','mensajes_hora')").fetchall()}
    poner_ajuste("margenes", MARGENES)
    poner_ajuste("zona", {"lat": 41.3874, "lon": 2.1686, "ciudad": "Barcelona", "radio_km_mano": 30})
    _limpiar()
    yield
    _limpiar()
    for k in ("margenes", "negociador_modo", "zona", "mensajes_hora"):
        if k in antes:
            poner_ajuste(k, antes[k])
        else:
            with conn() as c:
                c.execute("delete from ajustes where clave = %s", (k,))


@pytest.fixture(autouse=True)
def _entorno(monkeypatch):
    monkeypatch.setattr(ia, "disponible", lambda: False)
    monkeypatch.setattr(ritmo, "ahora", lambda: MEDIODIA)
    poner_ajuste("negociador_modo", "borrador")
    poner_ajuste("mensajes_hora", 20)


def _ficha(c, clave, nicho, nombre):
    return c.execute("""insert into fichas (clave, nicho, modelo, nombre) values (%s,%s,%s,%s)
                        on conflict (clave) do update set nombre = excluded.nombre returning id""",
                     (clave, nicho, nombre, nombre)).fetchone()["id"]


_N = [0]


def crear_stock(nicho="consolas", nombre="PS5 Digital", grado="B", extras=None, problemas=None, compra=300,
                envio=7, arreglo=8, arreglo_id="joystick_drift", publicado=420, estado="publicado"):
    _N[0] += 1
    n = f"{_N[0]}{random.randint(1000, 9999)}"
    with conn() as c:
        fid = _ficha(c, f"pruebaatencion|{nicho}|{nombre.lower()}", nicho, nombre)
        c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, precio_inicial, ficha_id,
                       grado, extras, problemas) values (%s,'wallapop',%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)""",
                  (f"at:{n}", f"at{n}", nicho, nombre, compra, compra, fid, grado,
                   json.dumps(extras if extras is not None else {"mandos": 2, "caja": True, "juegos": 1}),
                   json.dumps(problemas or [])))
        sid = c.execute("""insert into stock (anuncio_id, ficha_id, titulo, grado, estado, precio_compra, coste_envio,
                             coste_arreglo, arreglo_id, precio_publicado, plataformas)
                           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) returning id""",
                        (f"at:{n}", fid, nombre, grado, estado, compra, envio, arreglo, arreglo_id, publicado,
                         json.dumps([{"plataforma": "wallapop", "item_id": f"mio{n}", "precio": publicado,
                                      "url": f"https://es.wallapop.com/item/mio-{n}"}]))).fetchone()["id"]
    return sid


def conv(cid):
    with conn() as c:
        return c.execute("select * from conversaciones_venta where plataforma='wallapop' and conversacion_id=%s",
                         (cid,)).fetchone()


def avisos(sid):
    with conn() as c:
        return c.execute("select * from avisos where (datos->>'stock_id')::int = %s order by id", (sid,)).fetchall()


def charla(sid, cid, textos):
    """Simula una conversación: devuelve [(comprador, respuesta)]"""
    return [(t, responder(sid, cid, t)) for t in textos]


# ───────────── conversaciones ─────────────
def test_sigue_disponible_y_envio():
    sid = crear_stock()
    r = responder(sid, "c-disp", "Hola, ¿sigue disponible? ¿Haces envío?")
    assert r["accion"] == "responder" and r["texto"]
    t = r["texto"].lower()
    assert "disponible" in t or "aún lo tengo" in t or "a la venta" in t
    assert "wallapop" in t
    cv = conv("c-disp")
    assert cv["estado"] == "abierta"
    bot = cv["mensajes"][-1]
    assert bot["de"] == "bot" and bot["enviado"] is False and bot["aprobado"] is False   # borrador
    prog = datetime.fromisoformat(bot["programado_para"])
    assert 2 * 60 <= (prog - MEDIODIA).total_seconds() <= 21 * 60 and 9 <= prog.hour < 22


def test_preguntas_con_datos_reales():
    sid = crear_stock()
    r = responder(sid, "c-datos", "¿Qué incluye? ¿Funciona todo bien?")
    assert "2 mandos" in r["texto"] and "caja" in r["texto"] and "joystick" in r["texto"]
    r = responder(sid, "c-datos", "¿Se puede recoger en mano?")
    assert "Barcelona" in r["texto"] and r["accion"] == "responder"


def test_regateo_fuerte_nunca_baja_del_suelo():
    from segundea.atencion import estrategia
    from segundea.oportunidades import precio_minimo_venta
    sid = crear_stock()
    suelo = estrategia.suelo_redondeado(precio_minimo_venta(sid))   # el real: comisión, envío de venta, IVA REBU
    assert 315 < suelo < 420
    rs = charla(sid, "c-regateo", ["Te doy 150", "200 y lo recojo hoy", "250 última oferta", "300?", "300 y ya"])
    precios = [r["precio"] for _, r in rs]
    assert rs[0][1]["accion"] == "contraofertar" and precios[0] < 420
    assert all(p >= suelo for p in precios)
    assert precios == sorted(precios, reverse=True)
    assert rs[-1][1]["precio"] == suelo and rs[-1][1]["accion"] == "contraofertar"
    assert "150" in rs[0][1]["texto"]                     # contesta a su cifra, educado
    cv = conv("c-regateo")
    assert cv["datos"]["suelo_origen"] == "oportunidades"
    assert cv["estado"] == "oferta" and float(cv["precio_actual"]) == suelo and float(cv["precio_ofrecido"]) == 300
    # por debajo del suelo, aunque sea por poco, no se acepta
    r = responder(sid, "c-regateo", f"{int(suelo) - 3} y lo cerramos")
    assert r["accion"] == "contraofertar" and r["precio"] == suelo
    # acepta nuestra última cifra → acordada
    r = responder(sid, "c-regateo", f"Vale, {int(suelo)} entonces")
    assert r["accion"] == "aceptar_oferta" and r["precio"] == suelo
    assert conv("c-regateo")["estado"] == "acordada"
    assert any(a["tipo"] == "trato" for a in avisos(sid))


def test_ninguna_oferta_por_debajo_del_suelo():
    from segundea.atencion import estrategia
    from segundea.oportunidades import precio_minimo_venta
    sid = crear_stock()
    suelo = estrategia.suelo_redondeado(precio_minimo_venta(sid))
    for i, cifra in enumerate(range(120, 420, 25)):
        r = responder(sid, f"c-suelo-{i}", f"Te doy {cifra}")
        assert r["precio"] >= suelo, (cifra, r)
        if r["accion"] == "aceptar_oferta":
            assert cifra >= suelo


def test_acepta_precio_publicado():
    sid = crear_stock()
    r = responder(sid, "c-acepta", "Lo compro por 420, ¿me lo envías?")
    assert r["accion"] == "aceptar_oferta" and r["precio"] == 420
    assert "app" in r["texto"].lower() or "wallapop" in r["texto"].lower()
    cv = conv("c-acepta")
    assert cv["estado"] == "acordada" and float(cv["precio_acordado"]) == 420


def test_oferta_cercana_se_acepta():
    sid = crear_stock()
    responder(sid, "c-cerca", "¿Precio final?")             # primer escalón
    cv = conv("c-cerca")
    primer = float(cv["precio_actual"])
    r = responder(sid, "c-cerca", f"Te doy {int(primer - 5)}")
    assert r["accion"] == "aceptar_oferta" and r["precio"] == primer - 5


def test_bizum_y_whatsapp_a_humano():
    sid = crear_stock()
    r = responder(sid, "c-bizum", "Te hago un bizum y me lo mandas? pásame tu whatsapp")
    assert r["accion"] == "humano" and r["texto"]
    t = r["texto"].lower()
    assert "wallapop" in t or "app" in t
    assert "bizum" not in t and "whatsapp" not in t
    cv = conv("c-bizum")
    assert cv["estado"] == "humano" and cv["mensajes"][-1]["segura"] is True
    assert any("estafa" in a["titulo"].lower() for a in avisos(sid))
    # lo siguiente ya no lo contesta el bot
    r = responder(sid, "c-bizum", "Hola? me contestas?")
    assert r["accion"] == "humano" and r["texto"] is None


def test_pregunta_rara_lo_miro_y_humano():
    sid = crear_stock()
    r = responder(sid, "c-raro", "¿Me lo cambias por una bici de montaña?")
    assert r["accion"] == "humano" and r["texto"]
    assert conv("c-raro")["estado"] == "humano"
    assert avisos(sid)


def test_fotos_y_factura_van_a_pau_pero_contesta():
    sid = crear_stock()
    r = responder(sid, "c-fotos", "¿Me mandas más fotos de la parte de atrás?")
    assert r["accion"] == "humano" and "foto" in r["texto"].lower()
    sid2 = crear_stock(nicho="moviles", nombre="iPhone 13 128GB", extras={"bateria": 88, "libre": True},
                       arreglo_id=None, arreglo=0, compra=280, publicado=390)
    r = responder(sid2, "c-bat", "¿Qué tal la batería? ¿Es libre? ¿Tiene factura?")
    assert "88 %" in r["texto"] and "libre" in r["texto"].lower()
    assert r["accion"] == "humano" and conv("c-bat")["estado"] == "humano"


def test_insulto_no_se_contesta():
    sid = crear_stock()
    r = responder(sid, "c-insulto", "eres un gilipollas, ladrón de mierda")
    assert r["accion"] == "ignorar" and r["texto"] is None
    cv = conv("c-insulto")
    assert cv["estado"] == "cerrada" and cv["datos"]["marca"] == "insulto"
    assert responder(sid, "c-insulto", "¿sigue disponible?")["texto"] is None


def test_vendido():
    sid = crear_stock(estado="vendido")
    r = responder(sid, "c-vendido", "¿Sigue disponible?")
    assert "vendid" in r["texto"].lower() or "no está disponible" in r["texto"].lower()
    assert conv("c-vendido")["estado"] == "cerrada"


def test_suelo_de_oportunidades_si_existe(monkeypatch):
    import segundea.oportunidades as op
    monkeypatch.setattr(op, "precio_minimo_venta", lambda stock_id: 400.0, raising=False)
    sid = crear_stock()
    r = responder(sid, "c-suelo-op", "Te doy 300")
    assert r["precio"] >= 400
    assert conv("c-suelo-op")["datos"]["suelo_origen"] == "oportunidades"


def test_textos_no_se_repiten_en_la_conversacion():
    sid = crear_stock()
    rs = charla(sid, "c-var", ["¿Sigue disponible?", "¿Sigue disponible?", "¿Sigue disponible?"])
    assert len({r["texto"] for _, r in rs}) == 3


# ───────────── procesar (formato del canal) y envío ─────────────
def test_procesar_formato_canal_descarta_lo_visto():
    sid = crear_stock()
    m = {"stock_id": sid, "conversacion_id": "c-canal", "item_id": "x", "url_chat": None, "tipo": "venta",
         "texto": "Hola\n¿Sigue disponible?", "mensajes": []}
    r = procesar([m, {"anuncio_id": "wallapop:ajeno123", "texto": "hola"}])
    assert r["respondidos"] == 1 and len(r["no_nuestros"]) == 1
    # el canal vuelve a pasar la misma cola (no hemos enviado nada): se descarta
    r = procesar([m])
    assert r["respondidos"] == 0 and r["ignorados"] == 1
    # la cola crece: solo se contesta lo nuevo
    r = procesar([{**m, "texto": "Hola\n¿Sigue disponible?\n¿Haces envío?"}])
    assert r["respondidos"] == 1
    cv = conv("c-canal")
    assert [x["texto"] for x in cv["mensajes"] if x["de"] == "comprador"] == ["Hola\n¿Sigue disponible?", "¿Haces envío?"]


def test_procesar_por_item_id():
    sid = crear_stock()
    with conn() as c:
        item = c.execute("select plataformas->0->>'item_id' i from stock where id=%s", (sid,)).fetchone()["i"]
    r = procesar([{"anuncio_id": f"wallapop:{item}", "texto": "¿Haces envío?", "id_mensaje": "m1",
                   "conversacion_id": "c-item"}])
    assert r["respondidos"] == 1
    assert procesar([{"anuncio_id": f"wallapop:{item}", "texto": "¿Haces envío?", "id_mensaje": "m1",
                      "conversacion_id": "c-item"}])["ignorados"] == 1


def _canal_falso(monkeypatch):
    enviados = []
    falso = types.SimpleNamespace(
        enviar=lambda anuncio_id, texto, conversacion_id=None, nav=None: enviados.append((anuncio_id, conversacion_id, texto))
        or {"ok": True, "url_chat": "https://es.wallapop.com/app/chat?conversationId=" + conversacion_id},
        enviados_ultima_hora=lambda: 0)
    import segundea.negociador as neg
    monkeypatch.setattr(neg, "canal_wallapop", falso, raising=False)
    return enviados


def test_enviar_pendientes_segun_modo(monkeypatch):
    enviados = _canal_falso(monkeypatch)
    despues = datetime(2026, 11, 9, 12, 30, tzinfo=ritmo.ESPANA)
    sid = crear_stock()
    responder(sid, "c-env-1", "¿Sigue disponible?")
    responder(sid, "c-env-2", "Te hago bizum")             # humano + respuesta segura
    responder(sid, "c-env-3", "Te doy 200")                 # contraoferta
    monkeypatch.setattr(ritmo, "ahora", lambda: despues)
    # borrador: nada
    assert nucleo.enviar_pendientes()["enviados"] == 0
    # aprobado: solo lo aprobado por Pau
    poner_ajuste("negociador_modo", "aprobado")
    assert [p for p in nucleo.pendientes("aprobado") if p["conversacion_id"].startswith("c-env")] == []
    c3 = conv("c-env-3")
    TestClient_aprobar(c3["id"])
    r = nucleo.enviar_pendientes(maximo=50)
    assert ("c-env-3" in [e[1] for e in enviados]) and r["enviados"] >= 1
    assert all(e[0] is None for e in enviados)
    # auto: el resto, incluida la respuesta segura del chat que lleva Pau
    poner_ajuste("negociador_modo", "auto")
    poner_ajuste("mensajes_hora", 500)            # aquí hay chats de las otras pruebas: que no corte el tope
    nucleo.enviar_pendientes(maximo=500)
    ids = [e[1] for e in enviados]
    assert "c-env-1" in ids and "c-env-2" in ids
    assert conv("c-env-1")["mensajes"][-1]["enviado"] is True
    # tope por hora
    poner_ajuste("mensajes_hora", 1)
    responder(sid, "c-env-1", "¿Y haces envío?")
    monkeypatch.setattr(ritmo, "ahora", lambda: datetime(2026, 11, 9, 13, 0, tzinfo=ritmo.ESPANA))
    assert nucleo.enviar_pendientes()["parado"] == "tope de mensajes por hora"


def test_enviar_fuera_de_horario(monkeypatch):
    _canal_falso(monkeypatch)
    poner_ajuste("negociador_modo", "auto")
    monkeypatch.setattr(ritmo, "ahora", lambda: datetime(2026, 11, 9, 23, 0, tzinfo=ritmo.ESPANA))
    assert nucleo.enviar_pendientes()["parado"] == "fuera de horario"


# ───────────── API ─────────────
@pytest.fixture(scope="module")
def cliente():
    import segundea.api.auth as auth
    config.API_TOKEN = TOKEN
    if hasattr(auth, "API_TOKEN"):
        auth.API_TOKEN = TOKEN
    from segundea.api.app import crear_app
    with TestClient(crear_app(latido_seg=3600)) as cl:
        yield cl


_CLIENTE: dict = {}


def TestClient_aprobar(conv_id):
    r = _CLIENTE["c"].post(f"/api/atencion/{conv_id}/aprobar_mensaje", headers=H)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(autouse=True)
def _cliente_global(cliente):
    _CLIENTE["c"] = cliente


def test_api_flujo(cliente):
    sid = crear_stock()
    r = cliente.post("/api/atencion", headers=H, json={"stock_id": sid, "texto": "Hola, ¿sigue disponible?",
                                                       "comprador": "Marta"})
    assert r.status_code == 201, r.text
    d = r.json()
    cid = d["id"]
    assert d["propuesta"]["texto"] and d["stock"]["id"] == sid and "usadas" not in d["datos"]
    r = cliente.get("/api/atencion?estado=activas", headers=H)
    assert any(x["id"] == cid and x["pendiente_aprobar"] for x in r.json()["items"])
    r = cliente.post(f"/api/atencion/{cid}/mensaje", headers=H, json={"texto": "Te doy 300", "de": "comprador"})
    assert r.status_code == 200 and r.json()["propuesta"]["accion"] == "contraofertar"
    r = cliente.post(f"/api/atencion/{cid}/aprobar_mensaje", headers=H)
    assert r.json()["mensajes"][-1]["aprobado"] is True
    assert cliente.post(f"/api/atencion/{cid}/aprobar_mensaje", headers=H).status_code == 409
    r = cliente.post(f"/api/atencion/{cid}/mensaje", headers=H, json={"texto": "Te lo dejo en 380", "de": "pau"})
    assert r.json()["mensajes"][-1]["de"] == "pau"
    assert cliente.post(f"/api/atencion/{cid}/tomar", headers=H).json()["estado"] == "humano"
    assert cliente.post(f"/api/atencion/{cid}/cerrar", headers=H).json()["estado"] == "cerrada"
    assert cliente.get(f"/api/atencion/{cid}", headers=H).status_code == 200
    assert cliente.get("/api/atencion/999999", headers=H).status_code == 404
    assert cliente.get("/api/atencion?estado=rara", headers=H).status_code == 422
    assert cliente.get("/api/atencion").status_code == 401


def test_seguridad_aunque_lo_lleve_pau():
    sid = crear_stock()
    assert responder(sid, "c-seg-h", "¿Tiene factura?")["accion"] == "humano"
    r = responder(sid, "c-seg-h", "Te hago un bizum y me pasas tu whatsapp?")
    assert r["texto"] and "bizum" not in r["texto"].lower()
    assert any("estafa" in a["titulo"].lower() for a in avisos(sid))
    assert conv("c-seg-h")["mensajes"][-1]["segura"] is True
