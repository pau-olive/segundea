"""Ampliación 9/11 (ofertar · comprar · a la venta · envíos) contra los módulos REALES
(segundea.acciones, segundea.mercado, segundea.negociador.estrategia), sin stubs.
Base de pruebas propia: segundea_api_test (muestra + `python -m segundea migrar`).

    DATABASE_URL=.../segundea_api_test PYTHONPATH=. pytest tests/test_api_venta.py
Solo toca sus filas (anuncios 'pv:*', ficha 'pruebaventa|*' y su stock/envíos/ventas propias)."""
import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

from segundea import config
from segundea.db import conn

TOKEN = "token-venta-456"
H = {"Authorization": f"Bearer {TOKEN}"}
AHORA = dt.datetime.now(dt.timezone.utc)
D: dict = {}


def _base() -> str:
    return config.DATABASE_URL.rsplit("/", 1)[-1].split("?")[0]


def _limpiar():
    with conn() as c:
        ids = [r["id"] for r in c.execute("""select s.id from stock s left join fichas f on f.id = s.ficha_id
                 where s.anuncio_id like 'pv:%%' or f.clave like 'pruebaventa|%%'""").fetchall()]
        propias = [f"propia:{i}" for i in ids]
        c.execute("delete from ventas where anuncio_id = any(%s) or anuncio_id like 'pv:%%'", (propias,))
        c.execute("delete from historial where anuncio_id = any(%s)", (propias,))
        c.execute("delete from anuncios where id = any(%s)", (propias,))
        c.execute("delete from stock where id = any(%s)", (ids,))       # envíos en cascada
        c.execute("delete from oportunidades where anuncio_id like 'pv:%%'")
        c.execute("delete from negociaciones where anuncio_id like 'pv:%%'")
        c.execute("delete from precios where ficha_id in (select id from fichas where clave like 'pruebaventa|%%')")
        c.execute("delete from anuncios where id like 'pv:%%'")
        c.execute("delete from fichas where clave like 'pruebaventa|%%'")


def _anuncio(c, n, precio, estado="activo", grado="B", fin=None, dias=1, lat=41.39, lon=2.17, ciudad="Barcelona"):
    c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, precio_inicial, ciudad, lat, lon,
                   envio, imagenes, url, publicado_en, primera_vez, ultima_vez, estado, fin_en, ficha_id, grado,
                   extras, normalizado_en, normalizado_por, conf_norm, vendedor_id)
                 values (%s,'wallapop',%s,'consolas',%s,%s,%s,%s,%s,%s,true,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,
                         '{}',now(),'reglas',0.9,%s)""",
              (f"pv:{n}", f"pv{n}", f"Nintendo Switch OLED blanca {n}", precio, precio, ciudad, lat, lon,
               json.dumps([f"https://cdn.example/pv{n}.jpg"]), f"https://es.wallapop.com/item/switch-oled-pv{n}",
               AHORA - dt.timedelta(days=dias), AHORA - dt.timedelta(days=dias),
               fin or AHORA, estado, fin, D["ficha"], grado, f"vend{n}"))


@pytest.fixture(scope="module", autouse=True)
def base():
    if not _base().startswith("segundea_api"):
        pytest.exit(f"solo contra segundea_api*, no contra «{_base()}»")
    from segundea import migrar
    migrar.main([])
    _limpiar()
    with conn() as c:
        D["ficha"] = c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre)
            values ('pruebaventa|consolas|nintendo|switch-oled|blanca','consolas','nintendo','switch-oled','blanca',
                    'Switch OLED Prueba Venta') returning id""").fetchone()["id"]
        # 14 ventas reales en el último mes (precios 250-290) y 6 activos: confianza suficiente para estimar()
        for i in range(14):
            fin = AHORA - dt.timedelta(days=1 + i * 2)
            _anuncio(c, 100 + i, 250 + (i * 3) % 41, estado="vendido", fin=fin, dias=6 + i % 5 + i * 2)
            c.execute("""insert into ventas (anuncio_id, ficha_id, grado, precio, peso, motivo, dias, fecha)
                         values (%s,%s,'B',%s,0.9,'vendido',%s,%s)""",
                      (f"pv:{100 + i}", D["ficha"], 250 + (i * 3) % 41, 6 + i % 5, fin))
        for i in range(6):
            _anuncio(c, 200 + i, 275 + i * 5, dias=3 + i)
        # la oportunidad a comprar (Madrid, con envío) y una muy cerca (a mano)
        _anuncio(c, 1, 230, lat=40.4168, lon=-3.7038, ciudad="Madrid")
        _anuncio(c, 2, 240)
        # un anuncio de Wallapop que no es de esta prueba (inventado) para publicar con su URL
        c.execute("""insert into anuncios (id, plataforma, item_id, titulo, precio, precio_inicial, url)
                     values ('wallapop:9990001', 'wallapop', '9990001', 'Anuncio inventado', 100, 100,
                             'https://es.wallapop.com/item/anuncio-inventado-9990001')
                     on conflict (id) do nothing""")
        url = c.execute("select url, item_id from anuncios where plataforma='wallapop' and id not like 'pv:%%' "
                        "and url is not null limit 1").fetchone()
        D["url_real"], D["item_real"] = url["url"], url["item_id"]
    from segundea.mercado import recalcular, estimar
    recalcular(D["ficha"])
    D["est"] = estimar(D["ficha"], "B", {})
    assert D["est"]["precio"], D["est"]
    with conn() as c:
        for n, compra, envio in ((1, 230, 7), (2, 240, 0)):
            desglose = {"A": {"precio_venta": 265, "compra": compra, "envio_compra": envio, "envio_venta": 0,
                              "comision": 0, "material": 1, "pieza": 0, "horas": 0.5, "coste_horas": 6, "riesgo": 0,
                              "iva_rebu": 6, "perdidas": 2.8, "beneficio": 265 - compra - envio - 15.8,
                              "rentabilidad": 0.1, "dias_venta": 6, "prob_14d": 0.8},
                        "elegida": "A", "precio_ref": D["est"]}
            c.execute("""insert into oportunidades (anuncio_id, via, precio_compra, precio_venta, costes, beneficio,
                           rentabilidad, dias_venta, prob_14d, riesgo, nota, apertura, maximo, desglose)
                         values (%s,'A',%s,265,%s,%s,0.1,6,0.8,'bajo',72,%s,%s,%s::jsonb)""",
                      (f"pv:{n}", compra, 15.8 + envio, 265 - compra - envio - 15.8, compra - 45, compra - 10,
                       json.dumps(desglose)))
    yield
    _limpiar()


@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    from segundea.api.app import crear_app
    with TestClient(crear_app()) as c:
        yield c


def _contadores(cliente):
    return cliente.get("/api/envios", headers=H).json()["contadores"]


# ───────────── ofertar ─────────────
def test_ofertas_en_detalle(cliente):
    from segundea.negociador import estrategia as E
    d = cliente.get("/api/oportunidades/pv:1", headers=H).json()
    o = d["ofertas"]
    a, m = E.limites(185, 220, 230, 400)
    assert o["sugerida"] == a and o["maximo"] == m and o["pedido"] == 230 and o["comprar_por"] == 230
    assert o["escalera"] == E.escalera(a, m)
    esc = o["escalera"]
    assert esc[0] == o["sugerida"] and esc[-1] == o["maximo"] and 3 <= len(esc) <= 4
    subidas = [esc[i + 1] - esc[i] for i in range(len(esc) - 1)]
    assert all(s > 0 for s in subidas) and subidas == sorted(subidas, reverse=True)


def test_ofertar_y_comprar_a_lo_acordado(cliente):
    r = cliente.post("/api/oportunidades/pv:1/accion", headers=H, json={"accion": "ofertar", "precio": 190})
    assert r.status_code == 200 and r.json()["estado"] == "negociando", r.text
    nid = r.json()["negociacion_id"]
    assert nid, r.json()
    with conn() as c:
        assert float(c.execute("select apertura from negociaciones where id=%s", (nid,)).fetchone()["apertura"]) == 190
        c.execute("update negociaciones set precio_acordado = 205 where id = %s", (nid,))
    assert cliente.get("/api/oportunidades/pv:1", headers=H).json()["ofertas"]["comprar_por"] == 205
    antes = _contadores(cliente)
    r = cliente.post("/api/oportunidades/pv:1/accion", headers=H, json={"accion": "comprar"})
    d = r.json()
    assert r.status_code == 200 and d["estado"] == "aprobada" and d["precio"] == 205 and d["envio_id"], d
    D["stock_compra"], D["envio_entrada"] = d["stock_id"], d["envio_id"]
    e = cliente.get(f"/api/envios?stock_id={d['stock_id']}", headers=H).json()["items"]
    assert len(e) == 1 and e[0]["sentido"] == "entrada" and e[0]["estado"] == "pendiente"
    assert e[0]["coste"] == 7 and e[0]["precio"] == 205 and e[0]["contraparte_ciudad"] == "Madrid"
    assert e[0]["titulo"].startswith("Nintendo Switch OLED") and e[0]["foto"]
    assert _contadores(cliente)["en_camino_a_mi"] == antes["en_camino_a_mi"] + 1
    # repetir «comprar» no duplica ni stock ni envío
    assert cliente.post("/api/oportunidades/pv:1/accion", headers=H, json={"accion": "comprar"}).json()["stock_id"] \
        == d["stock_id"]
    assert len(cliente.get(f"/api/envios?stock_id={d['stock_id']}", headers=H).json()["items"]) == 1


def test_comprar_a_mano_envio_en_mano(cliente):
    d = cliente.post("/api/oportunidades/pv:2/accion", headers=H, json={"accion": "comprar"}).json()
    assert d["precio"] == 240
    e = cliente.get(f"/api/envios?stock_id={d['stock_id']}", headers=H).json()["items"][0]
    assert e["transportista"] == "en mano" and e["coste"] == 0
    D["stock_mano"] = d["stock_id"]


# ───────────── envíos ─────────────
def test_envio_entrada_entregado_pasa_a_en_casa(cliente):
    eid, sid = D["envio_entrada"], D["stock_compra"]
    r = cliente.patch(f"/api/envios/{eid}", headers=H, json={"estado": "en_transito", "transportista": "Correos",
                                                              "seguimiento": "PK123ES", "coste": 6.5})
    e = r.json()
    assert e["estado"] == "en_transito" and e["enviado_en"] and not e["entregado_en"] and e["seguimiento"] == "PK123ES"
    s = cliente.get("/api/stock?estado=en_camino", headers=H).json()["items"]
    assert next(x for x in s if x["id"] == sid)["coste_envio"] == 6.5
    e = cliente.patch(f"/api/envios/{eid}", headers=H, json={"estado": "entregado"}).json()
    assert e["entregado_en"] and e["stock_estado"] == "en_casa"
    with conn() as c:
        assert c.execute("select estado from oportunidades where anuncio_id='pv:1'").fetchone()["estado"] == "comprada"


def test_envios_errores(cliente):
    assert cliente.patch("/api/envios/999999", headers=H, json={"notas": "x"}).status_code == 404
    assert cliente.patch(f"/api/envios/{D['envio_entrada']}", headers=H, json={"estado": "perdido"}).status_code == 422
    assert cliente.patch(f"/api/envios/{D['envio_entrada']}", headers=H, json={}).status_code == 422
    assert cliente.patch(f"/api/envios/{D['envio_entrada']}", headers=H, json={"coste": -1}).status_code == 422
    assert cliente.get("/api/envios?estado=raro", headers=H).status_code == 422
    assert cliente.get("/api/envios?sentido=lateral", headers=H).status_code == 422
    assert cliente.get("/api/envios").status_code == 401


# ───────────── a la venta ─────────────
def test_publicar_con_url_wallapop(cliente):
    sid = D["stock_compra"]
    cliente.patch(f"/api/stock/{sid}", headers=H, json={"estado": "fotos"})
    r = cliente.post(f"/api/stock/{sid}/publicar", headers=H, json={"precio": 279, "url": D["url_real"]})
    s = r.json()
    assert r.status_code == 200 and s["estado"] == "publicado" and s["precio_publicado"] == 279 and s["publicado_en"]
    p = s["plataformas"]
    assert len(p) == 1 and p[0]["plataforma"] == "wallapop" and p[0]["item_id"] == D["item_real"]
    assert p[0]["precio"] == 279 and p[0]["desde"]
    assert s["precio_sugerido"] == D["est"]["precio"]
    # republicar en la misma plataforma sustituye la entrada
    s = cliente.post(f"/api/stock/{sid}/publicar", headers=H, json={"precio": 275, "url": D["url_real"]}).json()
    assert len(s["plataformas"]) == 1 and s["plataformas"][0]["precio"] == 275
    r = cliente.post(f"/api/stock/{sid}/publicar", headers=H, json={"precio": 275, "url": "https://ebay.es/itm/1"})
    assert r.status_code == 422 and "Wallapop" in r.json()["error"]


def test_cambiar_precio_apunta_bajadas(cliente):
    sid = D["stock_compra"]
    s = cliente.post(f"/api/stock/{sid}/precio", headers=H, json={"precio": 265}).json()
    assert s["precio_publicado"] == 265 and s["bajadas"][-1]["de"] == 275 and s["bajadas"][-1]["a"] == 265
    assert s["plataformas"][0]["precio"] == 265
    assert cliente.post(f"/api/stock/{D['stock_mano']}/precio", headers=H, json={"precio": 200}).status_code == 409
    assert cliente.post(f"/api/stock/{sid}/precio", headers=H, json={"precio": 0}).status_code == 422
    assert cliente.post("/api/stock/999999/precio", headers=H, json={"precio": 10}).status_code == 404


def test_lista_a_la_venta_y_recomendaciones(cliente):
    sid = D["stock_compra"]
    est = D["est"]
    d = cliente.get("/api/venta", headers=H).json()
    x = next(i for i in d["items"] if i["id"] == sid)
    assert x["foto"] and x["precio_publicado"] == 265 and x["dias_publicado"] < 1
    assert x["precio_sugerido"] == est["precio"] and x["precio_rapido"] == est["rapido"]
    # el radar aún no sigue nuestro anuncio de la muestra con contadores: vienen del anuncio real
    assert "vistas" in x and "favoritos" in x and "conversaciones" in x
    coste = 205 + 6.5
    assert x["beneficio_si_vende"] == pytest.approx(265 - coste - 21 / 121 * (265 - 205), abs=0.01)
    assert x["recomendacion"]["accion"] in ("mantener", "subir")
    # lleva 20 días sin venderse → bajar (nunca por debajo de lo que costó)
    with conn() as c:
        c.execute("update stock set publicado_en = now() - interval '20 days' where id=%s", (sid,))
    x = next(i for i in cliente.get("/api/venta", headers=H).json()["items"] if i["id"] == sid)
    rec = x["recomendacion"]
    assert rec["accion"] == "bajar" and coste <= rec["precio"] < 265 and "20 días" in rec["motivo"]
    # muy por debajo del precio rápido y recién publicado → subir
    with conn() as c:
        c.execute("update stock set publicado_en = now(), precio_publicado = %s where id=%s",
                  (round(float(est["rapido"]) * 0.7), sid))
    x = next(i for i in cliente.get("/api/venta", headers=H).json()["items"] if i["id"] == sid)
    assert x["recomendacion"]["accion"] == "subir" and x["recomendacion"]["precio"] >= est["rapido"]
    with conn() as c:
        c.execute("update stock set precio_publicado = 265 where id=%s", (sid,))
    # lo que está en casa no está «a la venta»; lo que está en «fotos» sí, sin recomendación
    ids = {i["id"] for i in cliente.get("/api/venta", headers=H).json()["items"]}
    assert D["stock_mano"] not in ids
    cliente.patch(f"/api/stock/{D['stock_mano']}", headers=H, json={"estado": "fotos"})
    x = next(i for i in cliente.get("/api/venta", headers=H).json()["items"] if i["id"] == D["stock_mano"])
    assert x["recomendacion"] is None and x["dias_publicado"] is None and x["beneficio_si_vende"] is not None


def test_resumen_envios_y_a_la_venta(cliente):
    d = cliente.get("/api/resumen", headers=H).json()
    assert set(d["envios"]) == {"por_enviar", "en_camino_a_mi", "incidencias", "sin_confirmar"}
    assert d["a_la_venta"]["n"] >= 2 and d["a_la_venta"]["valor"] >= 265


def _habiles(desde: dt.date, hasta: dt.date) -> int:
    n, d = 0, desde
    while d < hasta:
        d += dt.timedelta(days=1)
        n += d.weekday() < 5
    return n


def test_vendido_con_envio_y_venta_propia(cliente):
    sid = D["stock_compra"]
    antes = _contadores(cliente)
    r = cliente.post(f"/api/stock/{sid}/vendido", headers=H, json={"precio": 262, "comision": 0, "envio": 0})
    d = r.json()
    assert r.status_code == 200 and d["estado"] == "vendido" and d["precio_venta"] == 262 and d["vendido_en"]
    assert d["venta_propia"] is True
    e = d["envio"]
    assert e["sentido"] == "salida" and e["estado"] == "pendiente" and e["precio"] == 262
    hoy = dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).date()
    plazo = dt.datetime.fromisoformat(e["plazo_envio"])
    assert _habiles(hoy, plazo.date()) == 3 and plazo.weekday() < 5
    assert _contadores(cliente)["por_enviar"] == antes["por_enviar"] + 1
    with conn() as c:
        v = c.execute("select * from ventas where anuncio_id = %s", (f"propia:{sid}",)).fetchone()
    assert v and v["propia"] and float(v["precio"]) == 262 and v["ficha_id"] == D["ficha"] and float(v["peso"]) == 1
    assert cliente.post(f"/api/stock/{sid}/vendido", headers=H, json={"precio": 262}).status_code == 409
    assert cliente.post(f"/api/stock/{sid}/publicar", headers=H, json={"precio": 262}).status_code == 409
    # flujo de la salida: enviado → entregado (sin confirmar) → confirmado (dinero liberado)
    e = cliente.patch(f"/api/envios/{e['id']}", headers=H, json={"estado": "enviado", "coste": 4.2}).json()
    assert e["enviado_en"]
    e = cliente.patch(f"/api/envios/{e['id']}", headers=H, json={"estado": "entregado"}).json()
    assert _contadores(cliente)["sin_confirmar"] == antes["sin_confirmar"] + 1
    e = cliente.patch(f"/api/envios/{e['id']}", headers=H, json={"estado": "confirmado"}).json()
    assert e["confirmado_en"] and e["dinero_liberado"] is True
    s = next(x for x in cliente.get("/api/stock?estado=vendido", headers=H).json()["items"] if x["id"] == sid)
    assert s["envio_venta"] == 4.2
    salidas = cliente.get("/api/envios?sentido=salida&estado=confirmado", headers=H).json()["items"]
    assert any(x["id"] == e["id"] for x in salidas)


def test_vendido_en_mano_sin_envio(cliente):
    sid = D["stock_mano"]
    d = cliente.post(f"/api/stock/{sid}/vendido", headers=H, json={"precio": 270, "en_mano": True}).json()
    assert d["estado"] == "vendido" and d["envio"] is None
    assert [x["sentido"] for x in cliente.get(f"/api/envios?stock_id={sid}", headers=H).json()["items"]] == ["entrada"]
    assert cliente.post("/api/stock/999999/vendido", headers=H, json={"precio": 1}).status_code == 404
    assert cliente.post(f"/api/stock/{sid}/vendido", headers=H, json={}).status_code == 422
