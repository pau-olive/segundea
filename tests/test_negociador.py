"""Conversaciones simuladas contra la base de pruebas (DATABASE_URL = segundea_negociador).

Cada prueba crea su anuncio 'test:neg-*' + oportunidad en 'negociando' y lo borra al acabar.
"""
import json
import uuid
from datetime import timedelta

import pytest

from segundea.db import conn
from segundea.migrar import main as migrar
from segundea.negociador import ia, nucleo, preparar, ritmo, siguiente_mensaje
from segundea.negociador import main as bucle


@pytest.fixture(scope="session", autouse=True)
def _esquema():
    migrar()


@pytest.fixture(autouse=True)
def _sin_ia(monkeypatch):
    monkeypatch.setattr(ia, "disponible", lambda: False)


@pytest.fixture
def anuncio():
    creados = []

    def crear(titulo="PS5 Digital con mando", nicho="consolas", precio=250, apertura=160, maximo=200,
              precio_venta=260, envio=True, estado_op="negociando"):
        aid = f"test:neg-{uuid.uuid4().hex[:10]}"
        with conn() as c:
            c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, precio_inicial, envio, url)
                         values (%s,'test',%s,%s,%s,%s,%s,%s,%s)""",
                      (aid, aid[9:], nicho, titulo, precio, precio, envio, f"https://es.wallapop.com/item/{aid[9:]}"))
            c.execute("""insert into oportunidades (anuncio_id, via, precio_compra, precio_venta, costes, beneficio,
                             rentabilidad, riesgo, nota, apertura, maximo, desglose, estado)
                         values (%s,'A',%s,%s,20,40,0.2,'bajo',80,%s,%s,'{}'::jsonb,%s)""",
                      (aid, precio, precio_venta, apertura, maximo, estado_op))
        creados.append(aid)
        return aid

    yield crear
    with conn() as c:
        for aid in creados:
            c.execute("delete from avisos where datos->>'anuncio_id'=%s", (aid,))
            c.execute("delete from negociaciones where anuncio_id=%s", (aid,))
            c.execute("delete from oportunidades where anuncio_id=%s", (aid,))
            c.execute("delete from anuncios where id=%s", (aid,))


def _neg(nid):
    with conn() as c:
        return c.execute("select * from negociaciones where id=%s", (nid,)).fetchone()


def _avisos(aid):
    with conn() as c:
        return c.execute("select * from avisos where datos->>'anuncio_id'=%s order by id", (aid,)).fetchall()


def _marcar_enviado(nid, hace_horas=0.0):
    """Lo que hace la API al aprobar: el último borrador pasa a enviado."""
    with conn() as c:
        n = c.execute("select mensajes from negociaciones where id=%s", (nid,)).fetchone()
        ms = n["mensajes"]
        en = (ritmo.ahora() - timedelta(hours=hace_horas)).isoformat(timespec="seconds")
        for m in ms:
            if m["de"] == "bot" and not m.get("enviado") and not m.get("obsoleto"):
                m["enviado"], m["enviado_en"] = True, en
        c.execute("update negociaciones set mensajes=%s::jsonb where id=%s", (json.dumps(ms), nid))


def _comprobar_borradores(neg):
    for m in neg["mensajes"]:
        if m["de"] == "bot":
            assert "programado_para" in m
            assert ritmo.es_horario(__import__("datetime").datetime.fromisoformat(m["programado_para"]))


# ── 1. vendedor que acepta ──
def test_vendedor_que_acepta(anuncio):
    aid = anuncio()
    nid = preparar(aid)
    n = _neg(nid)
    assert n["estado"] == "preparada" and n["modo"] == "borrador"
    assert n["mensajes"][0]["enviado"] is False and "?" in n["mensajes"][0]["texto"]
    assert preparar(aid) == nid                                   # idempotente
    _marcar_enviado(nid)
    r = siguiente_mensaje(nid, "Hola! Sí, funciona todo perfecto, sin drift y nada de ruido. Lleva un mando y la cuenta está borrada.")
    assert r["estado"] == "ofertado" and r["precio"] == 160 and "160" in r["texto"]
    _marcar_enviado(nid)
    r = siguiente_mensaje(nid, "Vale, trato hecho")
    n = _neg(nid)
    assert r["estado"] == "cerrada" and float(n["precio_acordado"]) == 160
    av = _avisos(aid)
    assert [a["tipo"] for a in av] == ["trato"] and av[0]["datos"]["precio"] == 160
    _comprobar_borradores(n)


# ── 2. vendedor que regatea ──
def test_vendedor_que_regatea(anuncio):
    aid = anuncio(titulo="iPhone 13 128GB", nicho="moviles", precio=450, apertura=340, maximo=390, precio_venta=420)
    nid = preparar(aid)
    _marcar_enviado(nid)
    r = siguiente_mensaje(nid, "Está libre de iCloud y operador, batería al 87%, todo original y con factura")
    assert r["estado"] == "ofertado" and r["precio"] == 340
    ofertas = [340]
    for texto in ["Uff, muy poco. Por 430 te lo dejo", "425 y no bajo más", "Venga, 415 último precio", "410"]:
        _marcar_enviado(nid)
        r = siguiente_mensaje(nid, texto)
        if r["estado"] in ("cerrada", "perdida"):
            break
        ofertas.append(r["precio"])
    n = _neg(nid)
    assert all(p <= 390 for p in ofertas)
    assert len(ofertas) - 1 <= 3
    subidas = [ofertas[i] - ofertas[i - 1] for i in range(1, len(ofertas))]
    assert all(subidas[i] < subidas[i - 1] for i in range(1, len(subidas)))
    assert n["estado"] == "perdida" and n["datos"]["reintentable"] is True
    assert "suerte" in n["mensajes"][-1]["texto"].lower() or "gracias" in n["mensajes"][-1]["texto"].lower()


def test_regatea_y_se_cierra_dentro_del_maximo(anuncio):
    aid = anuncio()
    nid = preparar(aid)
    siguiente_mensaje(nid, "funciona todo bien, sin drift, no hace ruido, 1 mando, cuenta borrada")
    r = siguiente_mensaje(nid, "por 230 te lo dejo")
    assert r["estado"] == "contraoferta" and 160 < r["precio"] <= 200
    r = siguiente_mensaje(nid, "venga, 195 y es tuya")
    assert r["estado"] == "cerrada" and r["precio"] == 195
    assert _avisos(aid)[-1]["tipo"] == "trato"


# ── 3. vendedor que pide Bizum ──
def test_vendedor_que_pide_bizum(anuncio):
    aid = anuncio()
    nid = preparar(aid)
    siguiente_mensaje(nid, "todo perfecto, sin drift")
    r = siguiente_mensaje(nid, "Vale, pero mejor me haces un bizum y te lo envío por correos")
    n = _neg(nid)
    assert r["pasar_a_humano"] is True and n["estado"] == "humano"
    assert "estafa" in n["motivo_humano"]
    assert "bizum" not in r["texto"].lower() or "wallapop" in r["texto"].lower()
    av = _avisos(aid)
    assert av[-1]["datos"]["motivo"] == "posible_estafa" and "Posible estafa" in av[-1]["titulo"]
    # en humano el bot ya no contesta solo
    r = siguiente_mensaje(nid, "¿entonces qué?")
    assert r["texto"] is None and _neg(nid)["estado"] == "humano"


# ── 4. vendedor que no contesta (y luego baja el precio) ──
def test_vendedor_que_no_contesta(anuncio):
    aid = anuncio()
    nid = preparar(aid)
    siguiente_mensaje(nid, "funciona todo bien, sin drift ni ruido")
    _marcar_enviado(nid, hace_horas=1)
    assert nucleo.revisar_sin_respuesta() == 0                       # aún es pronto
    _marcar_enviado(nid, hace_horas=0)
    with conn() as c:                                                # simulamos que se envió hace 30 h
        ms = _neg(nid)["mensajes"]
        ms[-1]["enviado_en"] = (ritmo.ahora() - timedelta(hours=30)).isoformat()
        c.execute("update negociaciones set mensajes=%s::jsonb where id=%s", (json.dumps(ms), nid))
    assert nucleo.revisar_sin_respuesta() == 1
    n = _neg(nid)
    assert n["mensajes"][-1]["accion"] == "recordatorio" and n["mensajes"][-1]["enviado"] is False
    _marcar_enviado(nid, hace_horas=50)
    assert nucleo.revisar_sin_respuesta() == 1
    n = _neg(nid)
    assert n["estado"] == "perdida" and n["datos"]["motivo_perdida"] == "sin respuesta"
    # el anuncio baja a 195 → se reabre con una oferta dentro del máximo
    with conn() as c:
        c.execute("update anuncios set precio=195 where id=%s", (aid,))
        c.execute("""insert into historial(anuncio_id, tipo, antes, despues)
                     values (%s,'precio','{"precio":250}','{"precio":195}')""", (aid,))
    assert nucleo.revisar_bajadas() == 1
    n = _neg(nid)
    assert n["estado"] == "ofertado" and float(n["precio_actual"]) == 195 and "195" in n["mensajes"][-1]["texto"]
    assert nucleo.revisar_bajadas() == 0                             # no se repite


# ── 5. vendedor que quiere quedar ──
def test_vendedor_que_quiere_quedar(anuncio):
    aid = anuncio(envio=False)
    nid = preparar(aid)
    assert "env" in _neg(nid)["mensajes"][0]["texto"].lower()       # pregunta si hace envío
    r = siguiente_mensaje(nid, "No hago envíos, solo en mano. Quedamos en Sants si quieres")
    assert r["pasar_a_humano"] and r["texto"] is None
    assert _neg(nid)["motivo_humano"] == "quiere quedar en mano"
    assert _avisos(aid)[-1]["datos"]["motivo"] == "humano"


# ── más casos ──
def test_estado_malo_descarta(anuncio):
    aid = anuncio()
    nid = preparar(aid)
    r = siguiente_mensaje(nid, "La verdad es que a veces no lee los discos y se apaga")
    n = _neg(nid)
    assert r["estado"] == "perdida" and n["datos"]["reintentable"] is False and r["texto"]


def test_defecto_baja_el_maximo(anuncio):
    aid = anuncio(titulo="Lego Star Wars 75192 Halcón Milenario", nicho="lego", precio=420, apertura=280, maximo=350)  # tope_articulo = 400
    nid = preparar(aid)
    r = siguiente_mensaje(nid, "Le falta alguna pieza pequeña, tiene instrucciones y caja")
    n = _neg(nid)
    assert float(n["maximo"]) == 315 and r["precio"] <= 315 and r["estado"] == "ofertado"
    assert "pieza" in r["texto"].lower()


def test_repregunta_lo_critico(anuncio):
    aid = anuncio(titulo="iPhone 13 128GB", nicho="moviles", precio=450, apertura=340, maximo=390)
    nid = preparar(aid)
    r = siguiente_mensaje(nid, "Batería al 90%, todo original")
    assert r["estado"] == "preguntando" and "icloud" in r["texto"].lower()
    r = siguiente_mensaje(nid, "sí, está libre")
    assert r["estado"] == "ofertado"


def test_rechaza_tope_y_despedida(anuncio):
    aid = anuncio()
    nid = preparar(aid)
    siguiente_mensaje(nid, "todo perfecto, sin drift ni ruido")
    r = siguiente_mensaje(nid, "no bajo, precio fijo")
    assert r["estado"] == "contraoferta" and r["precio"] == 200
    r = siguiente_mensaje(nid, "que no, lo siento")
    assert r["estado"] == "perdida"


def test_pregunta_que_no_sabe_va_a_humano(anuncio):
    aid = anuncio()
    nid = preparar(aid)
    siguiente_mensaje(nid, "todo perfecto, sin drift ni ruido")
    r = siguiente_mensaje(nid, "¿Tú de qué parte de Barcelona eres?")
    assert r["pasar_a_humano"] and _neg(nid)["estado"] == "humano"


def test_pregunta_que_sabe_contesta(anuncio):
    aid = anuncio()
    nid = preparar(aid)
    siguiente_mensaje(nid, "todo perfecto, sin drift ni ruido")
    r = siguiente_mensaje(nid, "¿Y cómo me pagarías?")
    assert r["estado"] == "ofertado" and "wallapop" in r["texto"].lower() and "160" in r["texto"]


def test_tope_chats_nuevos_dia(anuncio):
    with conn() as c:
        viejo = c.execute("select valor from ajustes where clave='chats_nuevos_dia'").fetchone()["valor"]
        c.execute("update ajustes set valor='2' where clave='chats_nuevos_dia'")
    try:
        ids = [preparar(anuncio()) for _ in range(3)]
        dias = [_neg(i)["dia_inicio"] for i in ids]
        assert dias[2] > dias[0]                      # el tercero se programa para otro día
        assert ritmo.es_horario(_neg(ids[2])["programado_para"])
    finally:
        with conn() as c:
            c.execute("update ajustes set valor=%s::jsonb where clave='chats_nuevos_dia'", (json.dumps(viejo),))


def test_bucle_crea_negociaciones_y_late(anuncio):
    aid = anuncio()
    r = bucle.una_vuelta()
    assert r["creadas"] >= 1
    with conn() as c:
        assert c.execute("select count(*) n from negociaciones where anuncio_id=%s", (aid,)).fetchone()["n"] == 1
    bucle.main(["--una-vez"])
    with conn() as c:
        s = c.execute("select ultimo_ok from salud where componente='negociador'").fetchone()
    assert s and s["ultimo_ok"] is not None


def test_anuncio_vendido_cierra_negociacion(anuncio):
    aid = anuncio()
    nid = preparar(aid)
    with conn() as c:
        c.execute("update anuncios set estado='vendido' where id=%s", (aid,))
    assert nucleo.revisar_anuncios() >= 1 and _neg(nid)["estado"] == "perdida"
