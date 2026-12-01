"""Canal de Wallapop contra páginas HTML de prueba servidas en local (tests/html_wallapop).

Nada toca la web real ni ninguna cuenta. Necesita playwright + chromium en el venv
(PLAYWRIGHT_BROWSERS_PATH si no está en la ruta por defecto) y la base de pruebas (DATABASE_URL).
"""
import functools
import http.server
import json
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("playwright")


def _hay_chromium() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            return Path(pw.chromium.executable_path).exists()
    except Exception:  # noqa: BLE001
        return False


if not _hay_chromium():
    pytest.skip("falta Chromium de Playwright: python -m playwright install chromium", allow_module_level=True)

from segundea.db import conn
from segundea.migrar import main as migrar
from segundea.negociador import canal_wallapop as canal
from segundea.negociador import ia, navegador, ritmo
from segundea.negociador import main as bucle

HTML = Path(__file__).parent / "html_wallapop"
EN_HORARIO = canal.en_horario          # la de verdad, antes de que las pruebas la sustituyan
SLUG = "ps5-prueba-1322253921"


# Las páginas viven en carpetas que no se llaman «app» (un `rsync --exclude app` se las saltaba y las pruebas
# de la bandeja fallaban sin decir por qué): /app/chat se sirve desde buzon/chat.html.
PAGINAS = ["index.html", "login.html", "comun.js", "buzon/chat.html", "item/ps5-prueba-1322253921.html",
           "item/captcha-1.html", "item/mudo-1.html", "item/vendido-1.html"]
RUTAS = {"/app/chat": "/buzon/chat"}


class _Manejador(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        base = path.split("?", 1)[0].split("#", 1)[0]
        path = RUTAS.get(base, base) + path[len(base):]
        p = super().translate_path(path)
        if not Path(p).suffix and Path(p + ".html").exists():
            return p + ".html"
        return p

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def web():
    faltan = [p for p in PAGINAS if not (HTML / p).exists()]
    if faltan:
        pytest.fail(f"faltan páginas de prueba en {HTML}: {faltan} (¿copia incompleta del repo?)")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Manejador, directory=str(HTML)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(scope="module", autouse=True)
def _esquema():
    migrar()


@pytest.fixture(autouse=True)
def entorno(web, tmp_path, monkeypatch):
    monkeypatch.setenv("WALLAPOP_WEB", web)
    monkeypatch.setenv("SEGUNDEA_NAVEGADOR_DIR", str(tmp_path / "nav"))
    monkeypatch.setenv("SEGUNDEA_RITMO_FACTOR", "0.01")
    monkeypatch.setattr(canal, "en_horario", lambda momento=None: True)
    monkeypatch.setattr(ia, "disponible", lambda: False)
    # perfil del navegador SIEMPRE temporal y propio de cada prueba (nunca el de datos/)
    assert str(navegador.perfil_dir()).startswith(str(tmp_path)), navegador.perfil_dir()
    _limpiar_restos()
    canal.reanudar()
    with conn() as c:
        tope = c.execute("select max(id) m from avisos").fetchone()["m"] or 0
    yield
    canal.reanudar()
    with conn() as c:
        c.execute("delete from avisos where id > %s and (titulo like 'Freno en wallapop_chat%%' or titulo like 'Wallapop%%')",
                  (tope,))


def _limpiar_restos():
    """Lo que pudo dejar una pasada anterior cortada a medias: negociaciones/stock de prueba y su tope."""
    with conn() as c:
        c.execute("delete from avisos where datos->>'anuncio_id' like 'test:canal-%%'")
        c.execute("delete from negociaciones where anuncio_id like 'test:canal-%%'")
        c.execute("delete from anuncios where id like 'test:canal-%%'")
        c.execute("delete from stock where titulo = 'Mando PS5 (prueba canal)'")


def _con_sesion(nav, web):
    nav.contexto.add_cookies([{"name": "accessToken", "value": "x", "url": web}])


@pytest.fixture
def negociacion():
    creados = []

    def crear(slug=SLUG, mensajes=None, estado="ofertado", precio=250, datos=None):
        aid = f"test:canal-{uuid.uuid4().hex[:8]}"
        with conn() as c:
            c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, precio_inicial, envio, url)
                         values (%s,'test',%s,'consolas','PS5 Digital con mando',%s,%s,true,%s)""",
                      (aid, aid[11:], precio, precio, f"https://es.wallapop.com/item/{slug}"))
            esc = [160, 180, 192, 200]
            d = {"escalera": esc, "paso": -1, "preguntas": ["funciona", "drift"], "problemas": [], "usadas": [],
                 **(datos or {})}
            n = c.execute("""insert into negociaciones (anuncio_id, estado, apertura, maximo, mensajes, fase, datos)
                             values (%s,%s,160,200,%s::jsonb,'preguntas',%s::jsonb) returning id""",
                          (aid, estado, json.dumps(mensajes or []), json.dumps(d))).fetchone()["id"]
        creados.append(aid)
        return aid, n

    yield crear
    with conn() as c:
        for aid in creados:
            c.execute("delete from avisos where datos->>'anuncio_id'=%s", (aid,))
            c.execute("delete from negociaciones where anuncio_id=%s", (aid,))
            c.execute("delete from anuncios where id=%s", (aid,))


def _neg(nid):
    with conn() as c:
        return c.execute("select * from negociaciones where id=%s", (nid,)).fetchone()


def _ultimo_aviso_freno():
    with conn() as c:
        return c.execute("select * from avisos where titulo='Freno en wallapop_chat' order by id desc limit 1").fetchone()


# ── enviar ──
def test_enviar_escribe_y_confirma(web, negociacion):
    aid, _ = negociacion()
    with navegador.abrir() as nav:
        _con_sesion(nav, web)
        r = canal.enviar(aid, "Hola! ¿Sigue disponible? ¿Funciona todo bien?", nav, nuevo_chat=True)
        assert r["ok"]
        burbujas = nav.page.locator("[data-testid=message][data-own=true]")
        assert burbujas.count() == 1 and "Funciona todo bien" in burbujas.first.inner_text()
        assert nav.page.locator("textarea").input_value() == ""
    assert canal.frenado() is None


def test_enviar_sin_sesion_frena_y_avisa(negociacion):
    aid, _ = negociacion()
    with pytest.raises(canal.NoEnviado):
        canal.enviar(aid, "Hola!")
    assert canal.frenado() is not None
    assert "iniciar sesión" in _ultimo_aviso_freno()["cuerpo"]
    with pytest.raises(canal.CanalFrenado):          # no se reintenta solo
        canal.enviar(aid, "Hola!")


def test_captcha_frena(web, negociacion):
    aid, _ = negociacion(slug="captcha-1")
    with navegador.abrir() as nav:
        _con_sesion(nav, web)
        with pytest.raises(canal.CanalFrenado):
            canal.enviar(aid, "Hola!", nav)
    assert canal.frenado() is not None and "captcha" in _ultimo_aviso_freno()["cuerpo"]


def test_anuncio_vendido_no_frena(web, negociacion):
    aid, _ = negociacion(slug="vendido-1")
    with navegador.abrir() as nav:
        _con_sesion(nav, web)
        with pytest.raises(canal.NoEnviado, match="no está disponible"):
            canal.enviar(aid, "Hola!", nav)
    assert canal.frenado() is None


def test_envio_sin_confirmar_frena(web, negociacion):
    aid, _ = negociacion(slug="mudo-1")
    with navegador.abrir() as nav:
        _con_sesion(nav, web)
        with pytest.raises(canal.NoEnviado, match="sin confirmar"):
            canal.enviar(aid, "Hola!", nav)
    assert canal.frenado() is not None


def test_texto_prohibido_no_sale(negociacion):
    aid, _ = negociacion()
    with pytest.raises(canal.NoEnviado, match="prohibido"):
        canal.enviar(aid, "hazme un bizum al 612.345.678")


# ── topes ──
def test_topes(monkeypatch):
    monkeypatch.setattr(canal, "enviados_ultima_hora", lambda: 20)
    with pytest.raises(canal.FueraDeTopes, match="hora"):
        canal.comprobar_topes(False)
    monkeypatch.setattr(canal, "enviados_ultima_hora", lambda: 0)
    monkeypatch.setattr(canal, "chats_abiertos_hoy", lambda: 999)
    canal.comprobar_topes(False)                      # seguir un chat abierto sí
    with pytest.raises(canal.FueraDeTopes, match="chats nuevos"):
        canal.comprobar_topes(True)


def test_horario_9_22():
    assert EN_HORARIO(datetime(2026, 11, 9, 9, 0, tzinfo=ritmo.ESPANA))
    assert EN_HORARIO(datetime(2026, 11, 9, 21, 59, tzinfo=ritmo.ESPANA))
    assert not EN_HORARIO(datetime(2026, 11, 9, 22, 0, tzinfo=ritmo.ESPANA))
    assert not EN_HORARIO(datetime(2026, 11, 9, 8, 59, tzinfo=ritmo.ESPANA))


# ── leer ──
def test_leer_respuestas_engancha_a_su_negociacion(web, negociacion):
    aid, nid = negociacion(mensajes=[{"de": "bot", "texto": "Hola! ¿Funciona todo bien?", "en": "2026-11-09T10:00:00+01:00",
                                      "enviado": True, "canal": "wallapop"}], estado="preparada")
    with navegador.abrir() as nav:
        _con_sesion(nav, web)
        nuevos = canal.leer_respuestas(nav)
        assert [n["negociacion_id"] for n in nuevos] == [nid]
        assert nuevos[0]["texto"] == "Sí, todo perfecto\nsin drift"
        assert nuevos[0]["respuesta"]["estado"] == "ofertado"
        n = _neg(nid)
        assert [m["de"] for m in n["mensajes"]] == ["bot", "vendedor", "bot"]
        assert n["mensajes"][-1]["enviado"] is False          # la respuesta queda en borrador
        assert canal.leer_respuestas(nav) == []               # sin duplicar


def test_leer_sin_sesion_frena(negociacion):
    with pytest.raises(canal.CanalFrenado):
        canal.leer_respuestas()
    assert canal.frenado() is not None


# ── sesión ──
def test_iniciar_sesion_con_email_y_codigo(monkeypatch):
    monkeypatch.setattr(canal, "_esperar_codigo", lambda minutos: "123456")
    assert canal.iniciar_sesion("pau@prueba.es", "secreta", diagnostico=False) is True
    with conn() as c:
        av = c.execute("select * from avisos where titulo='Wallapop pide un código' order by id desc limit 1").fetchone()
    assert av and av["datos"]["motivo"] == "wallapop_codigo"
    assert canal.sesion_ok() is True                         # la sesión queda en el perfil persistente


def test_iniciar_sesion_mala_frena(monkeypatch):
    assert canal.iniciar_sesion("pau@prueba.es", "mala", diagnostico=False) is False
    assert canal.frenado() is not None


def test_codigo_por_ajuste():
    from segundea.db import poner_ajuste
    poner_ajuste("wallapop_codigo", "654321")
    assert canal._esperar_codigo(1) == "654321"
    from segundea.db import ajuste
    assert ajuste("wallapop_codigo") == ""


def test_leer_cookies_formatos(tmp_path):
    js = [{"domain": ".wallapop.com", "name": "accessToken", "value": "a", "path": "/", "expirationDate": 1893456000,
           "secure": True, "httpOnly": True, "sameSite": "no_restriction"},
          {"domain": ".google.com", "name": "NID", "value": "x"}]
    r = canal.leer_cookies(json.dumps(js))
    assert canal.leer_cookies([{"domain": ".wallapop.com", "name": "s", "value": "v"}])[0]["expires"] > 0
    assert r == [{"name": "accessToken", "value": "a", "domain": ".wallapop.com", "path": "/", "secure": True,
                  "httpOnly": True, "sameSite": "None", "expires": 1893456000.0}]
    txt = tmp_path / "cookies.txt"
    txt.write_text("# Netscape HTTP Cookie File\n#HttpOnly_.wallapop.com\tTRUE\t/\tTRUE\t1893456000\trefreshToken\tr\n"
                   ".otro.com\tTRUE\t/\tFALSE\t0\tx\ty\n")
    r = canal.leer_cookies(txt)
    assert len(r) == 1 and r[0]["name"] == "refreshToken" and r[0]["httpOnly"] is True


def test_importar_cookies_al_perfil():
    n = canal.importar_cookies([{"domain": ".wallapop.com", "name": "accessToken", "value": "a", "path": "/"}])
    assert n == 1
    with navegador.abrir() as nav:
        assert canal._tiene_cookie_sesion(nav)


# ── modos ──
def _m(de, **k):
    return {"de": de, "texto": f"texto {de} {uuid.uuid4().hex[:4]}", "en": "2026-11-09T10:00:00+01:00",
            "enviado": False, **k}


def test_pendientes_segun_modo(negociacion):
    pasado = (ritmo.ahora() - timedelta(minutes=5)).isoformat()
    futuro = (ritmo.ahora() + timedelta(hours=2)).isoformat()
    _, a = negociacion(mensajes=[_m("bot", programado_para=pasado)])                       # sin aprobar
    _, b = negociacion(mensajes=[_m("bot", programado_para=pasado, aprobado=True)])        # aprobado
    _, c = negociacion(mensajes=[_m("pau")])                                               # escrito por Pau
    _, d = negociacion(mensajes=[_m("bot", programado_para=futuro, aprobado=True)])        # aún no toca
    _, e = negociacion(mensajes=[_m("bot", programado_para=pasado)], estado="humano")      # pide a Pau
    _, f = negociacion(mensajes=[_m("bot", programado_para=pasado, obsoleto=True)])        # obsoleto
    mias = {a, b, c, d, e, f}
    sel = lambda modo: {p["negociacion_id"] for p in canal.pendientes(modo)} & mias
    assert sel("borrador") == set()
    assert sel("aprobado") == {b, c}
    assert sel("auto") == {a, b, c}


def test_ciclo_aprobado_envia_y_marca(web, negociacion):
    pasado = (ritmo.ahora() - timedelta(minutes=5)).isoformat()
    _, nid = negociacion(mensajes=[{"de": "bot", "texto": "Hola! ¿Funciona todo bien?", "en": pasado, "enviado": False,
                                    "aprobado": True, "programado_para": pasado}], estado="preparada")
    with navegador.abrir() as nav:
        _con_sesion(nav, web)
        r = canal.ciclo("aprobado", nav)
    assert r["enviados"] == 1 and r["parado"] is None
    n = _neg(nid)
    m = n["mensajes"][0]
    assert m["enviado"] is True and m["canal"] == "wallapop" and m["enviado_en"]
    assert n["datos"]["chat_abierto_en"]
    assert r["leidos"] == 1                                   # y leyó la respuesta de la página de prueba


def test_ciclo_borrador_no_hace_nada():
    assert canal.ciclo("borrador") == {"enviados": 0, "leidos": 0, "parado": None}


def test_bucle_solo_usa_el_canal_en_aprobado_o_auto(monkeypatch):
    from segundea.db import ajuste, poner_ajuste
    llamadas = []
    monkeypatch.setattr(canal, "ciclo", lambda modo: llamadas.append(modo) or {"enviados": 0})
    viejo = ajuste("negociador_modo")
    try:
        poner_ajuste("negociador_modo", "borrador")
        bucle._proximo_canal = 0
        assert bucle.vuelta_canal() is None
        poner_ajuste("negociador_modo", "aprobado")
        assert bucle.vuelta_canal() == {"enviados": 0}
        assert bucle.vuelta_canal() is None                  # hasta dentro de 5-10 min, nada
        assert llamadas == ["aprobado"]
    finally:
        poner_ajuste("negociador_modo", viejo)


def test_diagnostico_hace_capturas_sin_enviar(web, negociacion):
    aid, _ = negociacion()
    pasos = canal.diagnostico(anuncio_id=aid)
    assert "error" not in pasos, pasos
    assert pasos["boton_chat"]["ok"] and pasos["tras_chat"]["pide_login"] is True
    assert Path(pasos["anuncio"]["captura"]).exists()
    assert "error" not in pasos


# ── ampliación 9/11 (c): chats de nuestros anuncios → atención; responder por conversación ──
@pytest.fixture
def stock_propio():
    with conn() as c:
        sid = c.execute("""insert into stock (titulo, precio_compra, estado, plataformas)
                           values ('Mando PS5 (prueba canal)', 15, 'publicado', %s::jsonb) returning id""",
                        (json.dumps([{"plataforma": "wallapop", "item_id": "mv777", "precio": 30,
                                      "url": "https://es.wallapop.com/item/mi-venta-777"}]),)).fetchone()["id"]
    yield sid
    with conn() as c:
        c.execute("delete from stock where id=%s", (sid,))


def test_leer_separa_chats_de_nuestros_anuncios(web, negociacion, stock_propio, monkeypatch):
    import sys
    import types
    recibido = []
    falso = types.ModuleType("segundea.atencion")
    falso.procesar = lambda mensajes: recibido.extend(mensajes) or len(mensajes)
    monkeypatch.setitem(sys.modules, "segundea.atencion", falso)
    _, nid = negociacion(mensajes=[{"de": "bot", "texto": "Hola! ¿Funciona todo bien?", "en": "2026-11-09T10:00:00+01:00",
                                    "enviado": True, "canal": "wallapop"}], estado="preparada")
    with navegador.abrir() as nav:
        _con_sesion(nav, web)
        r = canal.leer_respuestas(nav)
    assert sorted(x["tipo"] for x in r) == ["compra", "venta"]
    assert [x["negociacion_id"] for x in r if x["tipo"] == "compra"] == [nid]
    assert len(recibido) == 1
    v = recibido[0]
    assert v["stock_id"] == stock_propio and v["conversacion_id"] == "c2"
    assert v["texto"] == "Hola, ¿sigue disponible?\n¿Lo dejarías en 20?"
    assert len(_neg(nid)["mensajes"]) == 3          # la venta no se cuela en la negociación


def test_sin_modulo_de_atencion_no_tumba_la_lectura(web, negociacion, stock_propio, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "segundea.atencion", None)     # import falla
    with navegador.abrir() as nav:
        _con_sesion(nav, web)
        r = canal.leer_respuestas(nav)
    venta = [x for x in r if x["tipo"] == "venta"]
    assert venta and "error" in venta[0]


def test_enviar_por_conversacion(web):
    with navegador.abrir() as nav:
        _con_sesion(nav, web)
        r = canal.enviar(None, "Sí, sigue disponible. El precio es 30 €.", nav, conversacion_id="c2")
        assert r["ok"] and r["conversacion_id"] == "c2"
        assert "sigue disponible" in nav.page.locator("[data-testid=message][data-own=true]").last.inner_text()


def test_conversacion_de_url():
    assert canal.conversacion_de_url("https://es.wallapop.com/app/chat?conversationId=abc123") == "abc123"
    assert canal.conversacion_de_url("https://es.wallapop.com/app/chat?itemId=x") is None
