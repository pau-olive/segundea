"""Pruebas del radar: lógica pura + flujo contra la base (con Wallapop simulado)."""
from datetime import datetime, timedelta, timezone

import pytest

from segundea.radar import reglas

AHORA = datetime(2026, 11, 8, 12, tzinfo=timezone.utc)


# ───────────── Lógica pura ─────────────
def test_alta_precio_y_reservas():
    assert reglas.transiciones("activo", 100, 100, False) == ("activo", [])
    e, ev = reglas.transiciones("activo", 100, 90, False)
    assert e == "activo" and ev == [("precio", {"precio": 100.0}, {"precio": 90})]
    e, ev = reglas.transiciones("activo", 100, 100, True)
    assert e == "reservado" and [x[0] for x in ev] == ["reservado"]
    e, ev = reglas.transiciones("reservado", 100, 100, False)
    assert e == "activo" and [x[0] for x in ev] == ["desreservado"]


def test_vendido_y_reaparecido():
    e, ev = reglas.transiciones("reservado", 100, 100, True, vendido=True)
    assert e == "vendido" and [x[0] for x in ev] == ["vendido"]
    assert reglas.transiciones("vendido", 100, 100, False, vendido=True) == ("vendido", [])
    e, ev = reglas.transiciones("desaparecido", 100, 80, True)
    assert e == "reservado" and [x[0] for x in ev] == ["reaparecido", "precio", "reservado"]
    e, ev = reglas.transiciones("descartado", 100, 80, True)
    assert e == "descartado" and [x[0] for x in ev] == ["precio"]


def test_intervalos():
    h = lambda **k: reglas.intervalo(ahora=AHORA, azar=False, **k).total_seconds() / 3600
    assert h(estado="activo", publicado_en=AHORA - timedelta(days=60), con_oportunidad=True) == 0.25
    assert h(estado="activo", publicado_en=AHORA - timedelta(hours=3)) == 2
    assert h(estado="activo", publicado_en=AHORA - timedelta(days=2)) == 3
    assert h(estado="activo", publicado_en=AHORA - timedelta(days=5)) == 5
    assert h(estado="activo", publicado_en=AHORA - timedelta(days=10)) == 8
    assert h(estado="activo", publicado_en=AHORA - timedelta(days=90)) == 12
    assert h(estado="reservado", publicado_en=AHORA - timedelta(days=90)) == 1
    assert h(estado="activo", publicado_en=AHORA, irrelevante=True) == 12


def _a(**k):
    base = {"id": "wallapop:v", "vendedor_id": "u1", "titulo": "PS5 digital con 2 mandos", "precio": 300,
            "foto_hash": "ffffffff00000000", "publicado_en": AHORA - timedelta(days=10),
            "fin_en": AHORA - timedelta(hours=5)}
    base.update(k)
    return base


def test_republicado_por_foto_y_titulo():
    viejo = _a()
    nuevo = _a(id="wallapop:n", titulo="Consola", foto_hash="ffffffff00000003", publicado_en=AHORA)
    assert reglas.motivo_republicado(viejo, nuevo)[0] == "foto"
    nuevo = _a(id="wallapop:n", titulo="PS5 Digital con 2 mandos!", foto_hash=None, publicado_en=AHORA)
    assert reglas.motivo_republicado(viejo, nuevo)[0] == "titulo"


def test_no_republicado():
    viejo = _a()
    # otro vendedor
    assert reglas.motivo_republicado(viejo, _a(id="wallapop:n", vendedor_id="u2", publicado_en=AHORA)) is None
    # nada parecido
    assert reglas.motivo_republicado(viejo, _a(id="wallapop:n", titulo="Lego 75192 Halcón",
                                               foto_hash="0000000000ffffff", publicado_en=AHORA)) is None
    # solo título pero precio muy distinto (otra unidad / otro artículo)
    assert reglas.motivo_republicado(viejo, _a(id="wallapop:n", foto_hash=None, precio=90, publicado_en=AHORA)) is None
    # solo título y publicado mucho antes de que el viejo desapareciera (tienda con varias unidades)
    assert reglas.motivo_republicado(viejo, _a(id="wallapop:n", foto_hash=None,
                                               publicado_en=AHORA - timedelta(days=5))) is None
    # anterior al viejo
    assert reglas.motivo_republicado(viejo, _a(id="wallapop:n", publicado_en=AHORA - timedelta(days=20))) is None
    # demasiado lejos en el tiempo
    assert reglas.motivo_republicado(viejo, _a(id="wallapop:n", publicado_en=AHORA + timedelta(days=40))) is None


# ───────────── Flujo contra la base (Wallapop simulado) ─────────────
PREF = "tstradar"


def _item(n, precio=100.0, reservado=False, user="tstuser", titulo=None):
    ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    return {"id": f"{PREF}{n}", "user_id": user, "title": titulo or f"Nintendo Switch OLED blanca {n}",
            "description": "como nueva", "category_id": 24200, "price": {"amount": precio, "currency": "EUR"},
            "images": [{"urls": {"medium": f"https://cdn.example/{PREF}{n}.jpg?pictureSize=W640"}}],
            "reserved": {"flag": reservado}, "location": {"city": "Barcelona"},
            "shipping": {"user_allows_shipping": True}, "web_slug": f"s-{n}", "created_at": ms, "modified_at": ms}


def _det(n, precio=100.0, reservado=False, vendido=False, fav=1, titulo=None):
    d = {"id": f"{PREF}{n}", "title": {"original": titulo or f"Nintendo Switch OLED blanca {n}"},
         "description": {"original": "como nueva"}, "price": {"cash": {"amount": precio}},
         "type_attributes": {"condition": {"value": "as_good_as_new"}, "brand": {"value": "Nintendo"}},
         "counters": {"views": 10, "favorites": fav, "conversations": 0}, "user": {"id": "tstuser"},
         "images": [{"urls": {"medium": f"https://cdn.example/{PREF}{n}.jpg?pictureSize=W640"}}],
         "modified_date": 1794165428}
    if reservado:
        d["reserved"] = {"flag": True}
    if vendido:
        d["sold"] = {"flag": True}
    return d


@pytest.fixture
def base(monkeypatch):
    from segundea.db import conn
    from segundea.radar import seguimiento, wallapop

    def limpiar():
        with conn() as c:
            c.execute("update anuncios set republicado_de=null where id like %s", (f"wallapop:{PREF}%",))
            c.execute("delete from anuncios where id like %s", (f"wallapop:{PREF}%",))
    limpiar()
    respuestas = {}

    def pedir(ruta, params=None, **k):
        r = respuestas[ruta]
        if r == 404:
            raise wallapop.NoExiste(ruta)
        return r
    monkeypatch.setattr(wallapop, "pedir", pedir)
    hashes = {}
    monkeypatch.setattr(seguimiento, "calcular_foto_hash", lambda url: hashes.get(url.split("/")[-1].split(".")[0]))
    yield respuestas, hashes
    limpiar()


def _fila(aid):
    from segundea.db import conn
    with conn() as c:
        return c.execute("select * from anuncios where id=%s", (aid,)).fetchone()


def _tipos(aid):
    from segundea.db import conn
    with conn() as c:
        return [r["tipo"] for r in c.execute("select tipo from historial where anuncio_id=%s order by id", (aid,))]


def test_flujo_completo(base):
    from segundea.radar import busqueda, detalle, revisar
    resp, hashes = base
    aid = f"wallapop:{PREF}1"
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(1)]}}}, "meta": {}}
    assert busqueda.buscar("switch", "consolas") == [aid]
    f = _fila(aid)
    assert f["estado"] == "activo" and f["ultima_revision"] is None and _tipos(aid) == ["alta"]

    # detalle: condición, contadores, atributos, hash
    hashes[f"{PREF}1"] = "ffffffff00000000"
    resp[f"/items/{PREF}1"] = _det(1)
    d = detalle(aid)
    f = _fila(aid)
    assert d["condicion"] == "as_good_as_new" and f["condicion"] == "as_good_as_new"
    assert f["favoritos"] == 1 and f["atributos"]["brand"] == "Nintendo" and f["foto_hash"] == "ffffffff00000000"
    assert f["proxima_revision"] > f["ultima_revision"]

    # bajada de precio y reservado vistos en la búsqueda
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(1, 90, True)]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    f = _fila(aid)
    assert f["estado"] == "reservado" and float(f["precio"]) == 90
    assert _tipos(aid)[-2:] == ["precio", "reservado"]

    # 404 → desaparecido; vuelve a aparecer → reaparecido
    resp[f"/items/{PREF}1"] = 404
    assert revisar([aid]) == {"revisados": 1, "cambios": 1, "errores": 0}
    f = _fila(aid)
    assert f["estado"] == "desaparecido" and f["fin_en"] is not None
    resp[f"/items/{PREF}1"] = _det(1, 90)
    revisar([aid])
    f = _fila(aid)
    assert f["estado"] == "activo" and f["fin_en"] is None and "reaparecido" in _tipos(aid)

    # vendido por la marca sold del detalle
    resp[f"/items/{PREF}1"] = _det(1, 90, vendido=True)
    revisar([aid])
    f = _fila(aid)
    assert f["estado"] == "vendido" and f["fin_en"] is not None and f["proxima_revision"] is None
    assert _tipos(aid)[-1] == "vendido"


def test_republicado_en_base(base):
    from segundea.radar import busqueda, revisar
    resp, hashes = base
    viejo, nuevo = f"wallapop:{PREF}2", f"wallapop:{PREF}3"
    hashes[f"{PREF}2"] = "ffffffff00000000"
    hashes[f"{PREF}3"] = "ffffffff00000001"
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(2)]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    resp[f"/items/{PREF}2"] = _det(2)
    revisar([viejo])
    resp[f"/items/{PREF}2"] = 404
    revisar([viejo])
    assert _fila(viejo)["estado"] == "desaparecido"
    # el vendedor lo vuelve a subir con otro título pero la misma foto
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(3, titulo="Switch OLED")]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    resp[f"/items/{PREF}3"] = _det(3, titulo="Switch OLED")
    revisar([nuevo])
    assert _fila(viejo)["estado"] == "republicado"
    assert _fila(nuevo)["republicado_de"] == viejo
    assert _tipos(viejo)[-1] == "republicado"


def test_republicado_al_desaparecer_el_viejo(base):
    """El nuevo sale antes de que el viejo dé 404: se enlaza al detectar el 404."""
    from segundea.radar import busqueda, revisar
    resp, hashes = base
    viejo, nuevo = f"wallapop:{PREF}4", f"wallapop:{PREF}5"
    hashes[f"{PREF}4"] = "0f0f0f0f0f0f0f0f"
    hashes[f"{PREF}5"] = "0f0f0f0f0f0f0f0f"
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(4)]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    resp[f"/items/{PREF}4"] = _det(4)
    revisar([viejo])
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(5)]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    resp[f"/items/{PREF}5"] = _det(5)
    revisar([nuevo])
    assert _fila(nuevo)["republicado_de"] is None     # el viejo sigue vivo: no se toca
    resp[f"/items/{PREF}4"] = 404
    revisar([viejo])
    assert _fila(viejo)["estado"] == "republicado" and _fila(nuevo)["republicado_de"] == viejo


def test_otro_vendedor_no_es_republicado(base):
    from segundea.radar import busqueda, revisar
    resp, hashes = base
    hashes[f"{PREF}6"] = hashes[f"{PREF}7"] = "1234567812345678"
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(6)]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    resp[f"/items/{PREF}6"] = _det(6)
    revisar([f"wallapop:{PREF}6"])
    resp[f"/items/{PREF}6"] = 404
    revisar([f"wallapop:{PREF}6"])
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(7, user="otro")]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    d = _det(7); d["user"] = {"id": "otro"}
    resp[f"/items/{PREF}7"] = d
    revisar([f"wallapop:{PREF}7"])
    assert _fila(f"wallapop:{PREF}6")["estado"] == "desaparecido"


def test_destacados_no_cuentan_como_vistos():
    from segundea.radar.datos import de_busqueda
    it = _item(9)
    it["bump"] = {"type": "none"}
    assert de_busqueda(it)["bump"] is False
    it["bump"] = {"type": "city"}
    assert de_busqueda(it)["bump"] is True


def test_404_de_recien_publicado_no_es_desaparecido(base):
    from segundea.db import conn
    from segundea.radar import busqueda, revisar
    resp, _ = base
    aid = f"wallapop:{PREF}8"
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(8)]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    resp[f"/items/{PREF}8"] = 404
    revisar([aid])
    f = _fila(aid)
    assert f["estado"] == "activo" and f["ultima_revision"] is None and f["proxima_revision"] is not None
    # pasado el margen, el 404 sí cuenta
    with conn() as c:
        c.execute("update anuncios set primera_vez=now() - interval '3 hours' where id=%s", (aid,))
    revisar([aid])
    assert _fila(aid)["estado"] == "desaparecido"


# ───────────── Ampliación 9/11 ─────────────
def test_viejo_sin_ficha_cada_24h():
    h = lambda **k: reglas.intervalo(ahora=AHORA, azar=False, **k).total_seconds() / 3600
    assert h(estado="activo", publicado_en=AHORA - timedelta(days=40), sin_ficha=True) == 24
    assert h(estado="activo", publicado_en=AHORA - timedelta(days=40)) == 12
    assert h(estado="activo", publicado_en=AHORA - timedelta(days=5), sin_ficha=True) == 5
    assert h(estado="activo", publicado_en=AHORA - timedelta(days=40), sin_ficha=True, con_oportunidad=True) == 0.25


def test_descartado_no_se_sigue(base):
    from segundea.db import conn
    from segundea.radar import busqueda, revisar, seguimiento
    resp, _ = base
    aid = f"wallapop:{PREF}10"
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(10)]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    resp[f"/items/{PREF}10"] = _det(10)
    revisar([aid])
    with conn() as c:   # lo que hace el motor con no_es_producto
        c.execute("update anuncios set estado='descartado', proxima_revision=null where id=%s", (aid,))
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(10, 80)]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")       # visto otra vez en una búsqueda
    f = _fila(aid)
    assert f["estado"] == "descartado" and f["proxima_revision"] is None and float(f["precio"]) == 80
    with conn() as c:
        c.execute("update anuncios set proxima_revision=now() - interval '1 hour' where id=%s", (aid,))
    assert aid not in seguimiento.vencidos(100000)
    assert aid not in seguimiento.pendientes_detalle(100000)


@pytest.fixture
def stock_propio(base):
    from segundea.db import conn
    from segundea.radar import propios
    with conn() as c:
        sid = c.execute("""insert into stock (titulo, estado, precio_compra, plataformas)
                           values ('prueba radar', 'publicado', 100, %s::jsonb) returning id""",
                        ('[{"plataforma":"wallapop","item_id":"%s11","precio":150,"url":"u"},'
                         ' {"plataforma":"otra","item_id":"x"}]' % PREF,)).fetchone()["id"]
    propios.olvidar_cache()
    yield sid
    with conn() as c:
        c.execute("delete from stock where id=%s", (sid,))
    propios.olvidar_cache()


def _plataformas(sid):
    from segundea.db import conn
    with conn() as c:
        return c.execute("select plataformas from stock where id=%s", (sid,)).fetchone()["plataformas"]


def test_nuestro_anuncio_se_sigue_en_stock(base, stock_propio):
    from segundea.radar import propios
    resp, _ = base
    d = _det(11, 150, reservado=True, fav=7)
    d["counters"]["conversations"] = 3
    resp[f"/items/{PREF}11"] = d
    assert (stock_propio, f"{PREF}11") in propios.vencidos(1000)
    assert propios.revisar_vencidos(1000) >= 1
    p = _plataformas(stock_propio)
    assert p[0]["vistas"] == 10 and p[0]["favoritos"] == 7 and p[0]["conversaciones"] == 3
    assert p[0]["reservado"] is True and p[0]["vendido"] is False and p[0]["revisado_en"]
    assert p[0]["precio"] == 150 and p[1] == {"plataforma": "otra", "item_id": "x"}   # lo demás intacto
    assert (stock_propio, f"{PREF}11") not in propios.vencidos(1000)   # hasta dentro de una hora
    assert _fila(f"wallapop:{PREF}11") is None                       # no es un anuncio de mercado


def test_nuestro_anuncio_no_entra_como_mercado(base, stock_propio):
    from segundea.radar import busqueda
    resp, _ = base
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(11), _item(12)]}}}, "meta": {}}
    ids = busqueda.buscar("switch", "consolas")
    assert ids == [f"wallapop:{PREF}12"] and _fila(f"wallapop:{PREF}11") is None


def test_nuestro_anuncio_vendido_o_borrado(base, stock_propio):
    from segundea.db import conn
    from segundea.radar import propios
    resp, _ = base
    resp[f"/items/{PREF}11"] = _det(11, 150, vendido=True)
    propios.revisar_propio(stock_propio, f"{PREF}11")
    assert _plataformas(stock_propio)[0]["vendido"] is True
    with conn() as c:
        assert c.execute("select count(*) n from ventas where anuncio_id like %s",
                         (f"wallapop:{PREF}%",)).fetchone()["n"] == 0
    resp[f"/items/{PREF}11"] = 404
    propios.revisar_propio(stock_propio, f"{PREF}11")
    assert _plataformas(stock_propio)[0]["desaparecido"] is True
    assert (stock_propio, f"{PREF}11") not in propios.vencidos(1000)


def test_fuera_de_espana_entra_descartado(base):
    """Wallapop mezcla anuncios de Portugal/Italia: se guardan ya descartados y no se revisan."""
    from segundea.radar import busqueda, seguimiento
    resp, _ = base
    pt, it, es = _item(20, titulo="Comando PS4 Original Sunset Orange"), _item(21), _item(22)
    pt["location"] = {"city": "Azenhas", "postal_code": "3850-780", "country_code": "PT"}
    it["location"] = {"city": "Secondigliano", "postal_code": "80144", "country_code": "IT"}
    es["location"] = {"city": "Barcelona", "postal_code": "08001", "country_code": "ES"}
    resp["/search"] = {"data": {"section": {"payload": {"items": [pt, it, es]}}}, "meta": {}}
    ids = busqueda.buscar("switch", "consolas")
    assert len(ids) == 3
    for n in (20, 21):
        f = _fila(f"wallapop:{PREF}{n}")
        assert f["estado"] == "descartado" and f["proxima_revision"] is None, n
        assert f"wallapop:{PREF}{n}" not in seguimiento.pendientes_detalle(100000)
    assert _fila(f"wallapop:{PREF}22")["estado"] == "activo"
    # vuelve a salir en la búsqueda: sigue descartado
    busqueda.buscar("switch", "consolas")
    assert _fila(f"wallapop:{PREF}21")["estado"] == "descartado"


# ───────────── 13/11: oportunidades de anuncios que ya no existen · reputación de vendedores ─────────────
def _oportunidad(aid, estado="nueva"):
    from segundea.db import conn
    with conn() as c:
        c.execute("""insert into oportunidades (anuncio_id, via, precio_compra, precio_venta, costes, beneficio,
                       rentabilidad, riesgo, nota, desglose, estado)
                     values (%s,'A',100,150,5,40,0.4,'bajo',70,'{}'::jsonb,%s)
                     on conflict (anuncio_id) do update set estado=excluded.estado""", (aid, estado))


def _estado_op(aid):
    from segundea.db import conn
    with conn() as c:
        return c.execute("select estado from oportunidades where anuncio_id=%s", (aid,)).fetchone()["estado"]


def test_oportunidad_caduca_al_momento(base):
    from segundea.radar import busqueda, revisar
    resp, _ = base
    ids = [f"wallapop:{PREF}{n}" for n in (20, 21, 22)]
    resp["/search"] = {"data": {"section": {"payload": {"items": [_item(20), _item(21), _item(22)]}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    for n in (20, 21, 22):
        resp[f"/items/{PREF}{n}"] = _det(n)
    revisar(ids)
    _oportunidad(ids[0])
    _oportunidad(ids[1])
    _oportunidad(ids[2], "negociando")
    f = _fila(ids[0])
    # con oportunidad se revisa cada 15 min
    resp[f"/items/{PREF}20"] = _det(20, 95)
    revisar([ids[0]])
    f = _fila(ids[0])
    assert (f["proxima_revision"] - f["ultima_revision"]).total_seconds() <= 0.25 * 3600 * 1.1 + 5
    assert _estado_op(ids[0]) == "nueva"
    resp[f"/items/{PREF}20"] = 404                       # borrado → desaparecido → caduca ya
    resp[f"/items/{PREF}21"] = _det(21, vendido=True)    # vendido → caduca ya
    resp[f"/items/{PREF}22"] = 404                       # Pau está negociando: no se toca
    revisar(ids)
    assert _fila(ids[0])["estado"] == "desaparecido" and _estado_op(ids[0]) == "caducada"
    assert _fila(ids[1])["estado"] == "vendido" and _estado_op(ids[1]) == "caducada"
    assert _estado_op(ids[2]) == "negociando"


STATS = {"ratings": [{"type": "reviews", "value": 96}],
         "counters": [{"type": "publish", "value": 4}, {"type": "buys", "value": 3}, {"type": "sells", "value": 15},
                      {"type": "reviews", "value": 23}, {"type": "sold", "value": 12},
                      {"type": "reports_received", "value": 1}], "rating_average": 4.8}


def test_de_stats():
    from segundea.radar import vendedores
    assert vendedores.de_stats(STATS) == {"valoraciones": 23, "nota": 4.8, "vendidos": 15, "compras": 3,
                                          "publicados": 4, "denuncias": 1}
    assert vendedores.de_stats({}) == {"valoraciones": None, "nota": None, "vendidos": None, "compras": None,
                                       "publicados": None, "denuncias": None}


@pytest.fixture
def vendedores_prueba(base):
    from segundea.db import conn

    def limpiar():
        with conn() as c:
            c.execute("delete from vendedores where id like 'tstvend%'")
    limpiar()
    yield base
    limpiar()


def test_reputacion_solo_de_oportunidades_visibles(vendedores_prueba, monkeypatch):
    from segundea.db import conn
    from segundea.radar import busqueda, main, vendedores
    resp, _ = vendedores_prueba
    items = [_item(30, user="tstvendA"), _item(31, user="tstvendB"), _item(32, user="tstvendC")]
    resp["/search"] = {"data": {"section": {"payload": {"items": items}}}, "meta": {}}
    busqueda.buscar("switch", "consolas")
    _oportunidad(f"wallapop:{PREF}30")
    _oportunidad(f"wallapop:{PREF}31", "descartada")      # no visible: su vendedor no se pide
    # (32 no tiene oportunidad: tampoco)
    pend = [v for v in vendedores.pendientes(1000) if v.startswith("tstvend")]
    assert pend == ["tstvendA"]
    resp["/users/tstvendA/stats"] = STATS
    monkeypatch.setattr(main, "esperar_holgura", lambda *a, **k: True)
    monkeypatch.setattr(main, "busquedas_vencidas", lambda: [])
    monkeypatch.setattr(vendedores, "pendientes", lambda n: ["tstvendA"])
    est = main.nuevas_estadisticas()
    main.reputacion(est)
    assert est["vendedores"] == 1
    with conn() as c:
        v = c.execute("select * from vendedores where id='tstvendA'").fetchone()
    assert v["valoraciones"] == 23 and float(v["nota"]) == 4.8 and v["vendidos"] == 15 and v["denuncias"] == 1
    assert v["top"] is False and v["raw"]["stats"]["rating_average"] == 4.8
    monkeypatch.undo()
    assert "tstvendA" not in vendedores.pendientes(1000)          # datos frescos (< 24 h): no se vuelve a pedir
    with conn() as c:
        c.execute("update vendedores set actualizado_en = now() - interval '25 hours' where id='tstvendA'")
    assert "tstvendA" in vendedores.pendientes(1000)


def test_reputacion_frena_ante_403(vendedores_prueba, monkeypatch):
    from segundea.radar import main, vendedores, wallapop

    def frenado(ruta, params=None, **k):
        raise wallapop.Frenado("HTTP 429")
    monkeypatch.setattr(wallapop, "pedir", frenado)
    monkeypatch.setattr(main, "esperar_holgura", lambda *a, **k: True)
    monkeypatch.setattr(main, "busquedas_vencidas", lambda: [])
    monkeypatch.setattr(vendedores, "pendientes", lambda n: ["tstvendX", "tstvendY"])
    with pytest.raises(wallapop.Frenado):
        main.reputacion(main.nuevas_estadisticas())
