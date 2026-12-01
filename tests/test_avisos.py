"""Pruebas de segundea.avisos contra la base de pruebas (DATABASE_URL) y un servidor HTTP FALSO local
que imita Telegram, ntfy, Expo y healthchecks. No se publica nada en servicios reales."""
import json
import sys
import threading
import types
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from segundea import config, migrar
from segundea.db import conn
from segundea.salud import fallo

MADRID = __import__("zoneinfo").ZoneInfo("Europe/Madrid")
TOKEN_TG = "123:FALSO"
CHAT = "4242"


# ───────────── servidor falso ─────────────
class Falso:
    def __init__(self):
        self.peticiones = []          # (metodo_http, ruta, cuerpo)
        self.updates = []             # para getUpdates
        self.fallos = {}              # ruta → nº de veces que debe fallar con 500
        self.msg_id = 100

    def de(self, trozo):
        return [p for p in self.peticiones if trozo in p[1]]


def _arrancar(falso: Falso):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _responder(self, codigo, obj):
            datos = json.dumps(obj).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

        def do_GET(self):
            falso.peticiones.append(("GET", self.path, None, dict(self.headers)))
            self._responder(200, {"ok": True})

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            crudo = self.rfile.read(n) if n else b""
            try:
                cuerpo = json.loads(crudo) if crudo else None
            except ValueError:
                cuerpo = crudo.decode()
            falso.peticiones.append(("POST", self.path, cuerpo, dict(self.headers)))
            for ruta, veces in list(falso.fallos.items()):
                if ruta in self.path and veces > 0:
                    falso.fallos[ruta] = veces - 1
                    return self._responder(500, {"error": "caído a propósito"})
            if self.path.startswith(f"/bot{TOKEN_TG}/"):
                metodo = self.path.rsplit("/", 1)[1]
                if metodo == "getUpdates":
                    off = cuerpo.get("offset", 0)
                    res = [u for u in falso.updates if u["update_id"] >= off]
                    falso.updates = []
                    return self._responder(200, {"ok": True, "result": res})
                if metodo == "sendPhoto" and "rota" in cuerpo.get("photo", ""):
                    return self._responder(400, {"ok": False, "description":
                                                 "Bad Request: wrong file identifier/HTTP URL specified"})
                if metodo in ("sendPhoto", "sendMessage"):
                    falso.msg_id += 1
                    return self._responder(200, {"ok": True, "result": {"message_id": falso.msg_id}})
                return self._responder(200, {"ok": True, "result": True})
            if self.path.startswith("/bot"):
                return self._responder(401, {"ok": False, "description": "Unauthorized"})
            if self.path.startswith("/expo"):
                data = [{"status": "error", "message": "no registrado", "details": {"error": "DeviceNotRegistered"}}
                        if m["to"].startswith("muerto") else {"status": "ok", "id": "x"} for m in cuerpo]
                return self._responder(200, {"data": data})
            if self.path.startswith("/ntfy"):
                return self._responder(200, {"id": "ntfy1", "topic": cuerpo.get("topic")})
            self._responder(200, {"ok": True})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture(scope="session")
def servidor():
    falso = Falso()
    srv = _arrancar(falso)
    falso.url = f"http://127.0.0.1:{srv.server_address[1]}"
    yield falso
    srv.shutdown()


VARIABLES = ["TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID", "NTFY_URL", "NTFY_TOKEN", "SEGUNDEA_TOKEN", "SEGUNDEA_API_URL",
             "TELEGRAM_API_URL", "EXPO_PUSH_URL", "EXPO_ACCESS_TOKEN", "HEALTHCHECK_URL"]


# Tabla `envios` y columnas nuevas de stock según el contrato (Ampliación 9/11). La crea de verdad la
# migración 110 (agente api); aquí solo se asegura que exista en la base de pruebas.
ESQUEMA_ENVIOS = """
create table if not exists envios (
  id serial primary key,
  stock_id int not null references stock(id),
  sentido text not null check (sentido in ('entrada','salida')),
  estado text not null default 'pendiente'
         check (estado in ('pendiente','preparando','enviado','en_transito','entregado','confirmado','incidencia','devuelto')),
  transportista text, seguimiento text, coste numeric,
  plazo_envio timestamptz, creado_en timestamptz not null default now(),
  enviado_en timestamptz, entregado_en timestamptz, confirmado_en timestamptz, notas text);
alter table stock add column if not exists plataformas jsonb not null default '[]';
alter table stock add column if not exists precio_sugerido numeric;
alter table stock add column if not exists bajadas jsonb not null default '[]';
-- contabilidad (Ampliación 9/11 b; la crea de verdad la migración 120)
create table if not exists gastos (
  id serial primary key, fecha date not null, concepto text not null,
  categoria text not null check (categoria in ('material','envios','herramientas','cuota_autonomo','gestoria',
                                               'ia_software','transporte','otros')),
  importe numeric not null, iva_soportado numeric not null default 0, deducible boolean not null default true,
  stock_id int references stock(id), proveedor text, justificante text, notas text,
  creado_en timestamptz not null default now());
alter table stock add column if not exists factura_compra text;
alter table stock add column if not exists factura_venta text;
"""


@pytest.fixture(scope="session", autouse=True)
def esquema():
    migrar.main()
    with conn() as c:
        c.execute(ESQUEMA_ENVIOS)


@pytest.fixture(autouse=True)
def limpio(monkeypatch, servidor):
    for v in VARIABLES:
        monkeypatch.delenv(v, raising=False)
        if hasattr(config, v):
            monkeypatch.setattr(config, v, "")
    servidor.peticiones.clear()
    servidor.updates.clear()
    servidor.fallos.clear()
    with conn() as c:
        c.execute("delete from avisos; delete from avisos_incidentes; delete from avisos_estado; delete from push_tokens")
        c.execute("delete from salud; update limitador set pausado_hasta=null")
        c.execute("delete from envios where stock_id in (select id from stock where anuncio_id like 'test:%%')")
        c.execute("delete from stock where anuncio_id like 'test:%%' or titulo like 'test-dac7%%'")
        c.execute("delete from oportunidades where anuncio_id like 'test:%%'")
        c.execute("delete from precios where ficha_id in (select id from fichas where clave like 'test|%%')")
        c.execute("delete from anuncios where id like 'test:%%'")
        c.execute("delete from fichas where clave like 'test|%%'")
        # las oportunidades reales de la muestra no deben colarse en las pruebas de chollos
        c.execute("update oportunidades set avisada_en=coalesce(avisada_en, now())")
    yield


def configurar_todo(monkeypatch, servidor):
    monkeypatch.setenv("TELEGRAM_TOKEN", TOKEN_TG)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", CHAT)
    monkeypatch.setenv("TELEGRAM_API_URL", servidor.url)
    monkeypatch.setenv("NTFY_URL", servidor.url + "/ntfy/segundea-prueba")
    monkeypatch.setenv("SEGUNDEA_TOKEN", "secreto")
    monkeypatch.setenv("SEGUNDEA_API_URL", "https://segundea.ejemplo")
    monkeypatch.setenv("EXPO_PUSH_URL", servidor.url + "/expo")
    with conn() as c:
        c.execute("insert into push_tokens(token, plataforma) values ('ExponentPushToken[bueno]','android'),"
                  " ('muerto-1','android')")


def crear_oportunidad(n: int, nota: float = 85, foto: str = "https://cdn.falso/foto.jpg", estado: str = "nueva"):
    aid = f"test:{n}"
    with conn() as c:
        f = c.execute("""insert into fichas(clave, nicho, modelo, nombre) values ('test|switch-oled','consolas','oled','Switch OLED')
                         on conflict (clave) do update set nombre=excluded.nombre returning id""").fetchone()["id"]
        c.execute("""insert into anuncios(id, plataforma, item_id, nicho, titulo, precio, precio_inicial, ficha_id, grado,
                                          imagenes, url, ciudad, envio)
                     values (%s,'test',%s,'consolas','Nintendo Switch OLED blanca con caja',255,255,%s,'B',%s::jsonb,
                             'https://es.wallapop.com/item/falso','Badalona',true)""",
                  (aid, str(n), f, json.dumps([foto])))
        desglose = {"A": {"precio_venta": 320, "beneficio": 48, "exito": None}, "elegida": "A"}
        c.execute("""insert into oportunidades(anuncio_id, via, precio_compra, precio_venta, costes, beneficio, rentabilidad,
                                               dias_venta, prob_14d, riesgo, nota, apertura, maximo, desglose, estado)
                     values (%s,'A',255,320,17,48,0.18,6,0.8,'bajo',%s,225,262,%s::jsonb,%s)""",
                  (aid, nota, json.dumps(desglose), estado))
    return aid


def avisos(tipo=None):
    with conn() as c:
        if tipo:
            return c.execute("select * from avisos where tipo=%s order by id", (tipo,)).fetchall()
        return c.execute("select * from avisos order by id").fetchall()


# ───────────── chollos y envío ─────────────
def test_chollo_se_crea_una_vez_con_titulo():
    from segundea.avisos.chollos import crear_avisos_chollos
    crear_oportunidad(1, nota=85)
    crear_oportunidad(2, nota=60)                    # por debajo de aviso_nota_min (70)
    assert crear_avisos_chollos() == 1
    assert crear_avisos_chollos() == 0               # avisada_en marcada: no se repite
    a = avisos("chollo")
    assert len(a) == 1
    assert a[0]["titulo"] == "Switch OLED · +48 € · 255 €"
    assert "Venta 320 € − compra 255 € − costes 17 € = +48 € (18 %)" in a[0]["cuerpo"]
    assert a[0]["datos"]["anuncio_id"] == "test:1"
    print("\nAVISO CHOLLO:\n" + a[0]["titulo"] + "\n" + a[0]["cuerpo"])


def test_chollos_de_golpe_se_agrupan():
    from segundea.avisos.chollos import crear_avisos_chollos
    for i in range(3):
        crear_oportunidad(10 + i, nota=80 + i)
    assert crear_avisos_chollos(limite=2) == 3
    titulos = [a["titulo"] for a in avisos("chollo")]
    assert titulos[-1] == "1 chollos más"


def test_envio_por_los_tres_canales_sin_duplicados(monkeypatch, servidor):
    from segundea.avisos import enviar_pendientes
    from segundea.avisos.chollos import crear_avisos_chollos
    configurar_todo(monkeypatch, servidor)
    crear_oportunidad(1)
    crear_avisos_chollos()
    assert enviar_pendientes() == 1
    foto = servidor.de("/sendPhoto")
    assert len(foto) == 1
    teclado = foto[0][2]["reply_markup"]["inline_keyboard"][0]
    assert [b["text"] for b in teclado] == ["Comprar", "Negociar", "Descartar"]
    assert foto[0][2]["chat_id"] == CHAT
    ntfy = servidor.de("/ntfy")[0][2]
    assert ntfy["topic"] == "segundea-prueba"
    assert ntfy["actions"][0]["url"] == "https://segundea.ejemplo/api/oportunidades/test:1/accion"
    assert ntfy["actions"][0]["headers"]["Authorization"] == "Bearer secreto"
    assert json.loads(ntfy["actions"][2]["body"]) == {"accion": "descartar"}
    expo = servidor.de("/expo")[0][2]
    assert {m["to"] for m in expo} == {"ExponentPushToken[bueno]", "muerto-1"}
    with conn() as c:
        assert [r["token"] for r in c.execute("select token from push_tokens")] == ["ExponentPushToken[bueno]"]
    a = avisos("chollo")[0]
    assert a["enviado_en"] is not None and a["canales"]["telegram"]["ok"]
    n = len(servidor.peticiones)
    assert enviar_pendientes() == 0
    assert len(servidor.peticiones) == n             # nada se manda dos veces


def test_reintento_solo_al_canal_que_fallo(monkeypatch, servidor):
    from segundea.avisos import enviar_pendientes
    from segundea.salud import aviso_sistema
    configurar_todo(monkeypatch, servidor)
    servidor.fallos["/ntfy"] = 1
    aviso_sistema("Prueba", "cuerpo")
    assert enviar_pendientes() == 0
    a = avisos()[0]
    assert a["enviado_en"] is None and "ntfy" in a["error_envio"] and a["canales"]["telegram"]["ok"]
    assert enviar_pendientes() == 0                  # todavía en espera (1 min)
    with conn() as c:
        c.execute("update avisos set ultimo_intento = now() - interval '2 minutes'")
    tg_antes = len(servidor.de("/sendMessage"))
    assert enviar_pendientes() == 1
    assert len(servidor.de("/sendMessage")) == tg_antes      # Telegram no se repite
    assert len(servidor.de("/ntfy")) == 2
    assert avisos()[0]["enviado_en"] is not None


def test_foto_rota_cae_a_texto(monkeypatch, servidor):
    from segundea.avisos import enviar_pendientes
    from segundea.avisos.chollos import crear_avisos_chollos
    monkeypatch.setenv("TELEGRAM_TOKEN", TOKEN_TG)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", CHAT)
    monkeypatch.setenv("TELEGRAM_API_URL", servidor.url)
    crear_oportunidad(1, foto="https://cdn.falso/rota.jpg")
    crear_avisos_chollos()
    assert enviar_pendientes() == 1
    msg = servidor.de("/sendMessage")[0][2]
    assert "reply_markup" in msg and "Ver anuncio" in msg["text"]


def test_sin_canales_no_hace_nada(servidor):
    from segundea.avisos import enviar_pendientes
    from segundea.salud import aviso_sistema
    aviso_sistema("Prueba")
    assert enviar_pendientes() == 0
    assert servidor.peticiones == []
    assert avisos()[0]["intentos"] == 0


# ───────────── botones de Telegram ─────────────
@pytest.fixture
def acciones_falsas(monkeypatch):
    llamadas = []

    def aplicar_accion(anuncio_id, accion, precio=None, origen="web"):
        llamadas.append((anuncio_id, accion, origen))
        estado = {"comprar": "aprobada", "negociar": "negociando", "descartar": "descartada"}[accion]
        with conn() as c:
            c.execute("update oportunidades set estado=%s where anuncio_id=%s", (estado, anuncio_id))
        return {"ok": True, "estado": estado, "negociacion_id": None, "stock_id": 7 if accion == "comprar" else None}

    mod = types.ModuleType("segundea.acciones")
    mod.aplicar_accion = aplicar_accion
    monkeypatch.setitem(sys.modules, "segundea.acciones", mod)
    return llamadas


def _pulsacion(uid, chat, data, foto=True):
    msg = {"message_id": 101, "chat": {"id": int(chat)}}
    msg.update({"photo": [{}], "caption": "x"} if foto else {"text": "x"})
    return {"update_id": uid, "callback_query": {"id": f"cb{uid}", "from": {"id": int(chat)}, "message": msg,
                                                 "data": data}}


def test_botones_telegram(monkeypatch, servidor, acciones_falsas):
    from segundea.avisos import enviar_pendientes
    from segundea.avisos.chollos import crear_avisos_chollos
    from segundea.avisos.telegram_botones import recoger_pulsaciones
    from segundea.avisos.comun import leer_estado
    configurar_todo(monkeypatch, servidor)
    crear_oportunidad(1)
    crear_avisos_chollos()
    enviar_pendientes()
    aid = avisos("chollo")[0]["id"]
    servidor.updates = [_pulsacion(500, CHAT, f"s:comprar:{aid}"),
                        _pulsacion(501, CHAT, f"s:comprar:{aid}"),        # doble toque
                        _pulsacion(502, "999", f"s:descartar:{aid}")]     # chat ajeno
    assert recoger_pulsaciones(espera_seg=0) == 3
    assert acciones_falsas == [("test:1", "comprar", "telegram")]
    respuestas = [p[2]["text"] for p in servidor.de("/answerCallbackQuery")]
    assert respuestas == ["Comprado · stock #7 (en camino)", "Ya estaba: aprobada", "No autorizado"]
    edit = servidor.de("/editMessageCaption")[0][2]
    assert edit["reply_markup"] == {"inline_keyboard": []}
    assert "Comprado" in edit["caption"] and "Switch OLED" in edit["caption"]
    assert leer_estado("telegram_offset") == 503
    servidor.updates = [_pulsacion(500, CHAT, f"s:negociar:{aid}")]       # update viejo: offset lo ignora
    assert recoger_pulsaciones(espera_seg=0) == 0


# ───────────── vigilante ─────────────
def _ahora():
    with conn() as c:
        return c.execute("select now() n").fetchone()["n"]


def test_vigilante_latido_viejo_avisa_una_vez_y_recupera():
    from segundea.avisos.vigilante import vigilar
    with conn() as c:
        c.execute("insert into salud(componente, ultimo_ok) values ('motor', now() - interval '40 minutes'),"
                  " ('api', now())")
    r = vigilar()
    assert "latido:motor" in r["nuevos"] and "latido:api" not in r["abiertos"]
    assert vigilar()["nuevos"] == []                  # sin repetir
    with conn() as c:
        c.execute("update salud set ultimo_ok=now() where componente='motor'")
    assert vigilar()["cerrados"] == []               # histéresis: 1.ª vuelta limpia aún no cierra
    assert vigilar()["cerrados"] == ["latido:motor"]
    titulos = [a["titulo"] for a in avisos("vigilante")]
    assert titulos == ["Motor parado", "Recuperado: Motor parado"]
    print("\nAVISOS VIGILANTE:", titulos)


def test_vigilante_limitador_y_sin_anuncios():
    from segundea.avisos.vigilante import comprobar
    with conn() as c:
        c.execute("update limitador set pausado_hasta=now()+interval '20 minutes' where clave='wallapop'")
        c.execute("insert into salud(componente, ultimo_ok) values ('radar', now())")
    madrugada = datetime(2030, 1, 1, 3, 0, tzinfo=MADRID)
    mediodia = datetime(2030, 1, 1, 12, 0, tzinfo=MADRID)
    p = comprobar(madrugada)
    assert "limitador:wallapop" in p and "sin_anuncios" not in p
    assert "sin_anuncios" in comprobar(mediodia)


def test_vigilante_pico_de_errores():
    from segundea.avisos.vigilante import comprobar
    with conn() as c:
        c.execute("insert into salud(componente, ultimo_ok) values ('tareas', now())")
    claves = []
    for i in range(6):
        fallo("tareas", f"Error de prueba {i}")
        claves = list(comprobar())
    assert "errores:tareas" in claves


def test_vigilante_datos_raros():
    from segundea.avisos.vigilante import comprobar
    from segundea.avisos.comun import poner_estado
    ahora = _ahora()
    crear_oportunidad(1)
    with conn() as c:
        f = c.execute("select id from fichas where clave='test|switch-oled'").fetchone()["id"]
        hoy = ahora.astimezone(MADRID).date()
        c.execute("insert into precios(ficha_id, grado, fecha, mediana, n_comparables) values (%s,'B',%s,99999,8)",
                  (f, hoy))
        activos = c.execute("select count(*) n from anuncios where estado='activo'").fetchone()["n"]
    poner_estado("vigilante_activos", [[(ahora - timedelta(minutes=60)).astimezone(timezone.utc).isoformat(),
                                        activos + 1000]])
    p = comprobar(ahora)
    assert "precios_raros" in p and "Switch OLED B: 99999 €" in p["precios_raros"][1]
    assert "caida_activos" in p


def test_ping_externo(monkeypatch, servidor):
    from segundea.avisos.vigilante import ping_externo
    assert ping_externo([]) is False                  # sin HEALTHCHECK_URL no hace nada
    monkeypatch.setenv("HEALTHCHECK_URL", servidor.url + "/hc/uuid")
    assert ping_externo([]) and servidor.peticiones[-1][:2] == ("GET", "/hc/uuid")
    assert ping_externo(["latido:radar"]) and servidor.peticiones[-1][:2] == ("POST", "/hc/uuid/fail")


# ───────────── resumen y bucle ─────────────
def test_resumen_diario_a_las_21():
    from segundea.avisos.resumen import resumen_si_toca
    assert resumen_si_toca(datetime(2030, 1, 1, 20, 59, tzinfo=MADRID)) is False
    assert resumen_si_toca(datetime(2030, 1, 1, 21, 0, tzinfo=MADRID)) is True
    assert resumen_si_toca(datetime(2030, 1, 1, 22, 30, tzinfo=MADRID)) is False   # una vez al día
    r = avisos("resumen")
    assert len(r) == 1 and r[0]["titulo"].startswith("Resumen del 1/1")
    print("\nRESUMEN:\n" + r[0]["titulo"] + "\n" + r[0]["cuerpo"])


def test_vuelta_completa_hace_latido(monkeypatch, servidor):
    from segundea.avisos.main import vuelta
    configurar_todo(monkeypatch, servidor)
    crear_oportunidad(1)
    assert vuelta({}) is True
    with conn() as c:
        s = c.execute("select * from salud where componente='avisos'").fetchone()
    assert s and s["ultimo_ok"] is not None
    assert avisos("chollo")[0]["enviado_en"] is not None


def test_vuelta_no_muere_si_falla_un_paso(monkeypatch):
    from segundea.avisos import main as m

    def roto():
        raise RuntimeError("fallo de prueba")
    monkeypatch.setattr(m, "crear_avisos_chollos", roto)
    assert m.vuelta({}) is False
    with conn() as c:
        s = c.execute("select * from salud where componente='avisos'").fetchone()
    assert "fallo de prueba" in s["error"]


# ───────────── envíos (Ampliación 9/11) ─────────────
def _stock_con_envio(n, sentido, estado, **campos):
    aid = crear_oportunidad(n)
    with conn() as c:
        sid = c.execute("""insert into stock(anuncio_id, titulo, estado, precio_compra, precio_venta, comprado_en,
                                             precio_publicado)
                           values (%s, 'Switch OLED blanca', %s, 255, 310, %s, %s) returning id""",
                        (aid, campos.pop("stock_estado", "vendido" if sentido == "salida" else "en_camino"),
                         campos.pop("comprado_en", None) or _ahora(), campos.pop("precio_publicado", None))
                        ).fetchone()["id"]
        cols = ["stock_id", "sentido", "estado", *campos]
        eid = c.execute(f"insert into envios({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) returning id",
                        (sid, sentido, estado, *campos.values())).fetchone()["id"]
    return sid, eid


def test_avisos_de_envios_uno_por_caso():
    from segundea.avisos.envios import crear_avisos_envios
    ahora = _ahora()
    _, plazo = _stock_con_envio(1, "salida", "pendiente", plazo_envio=ahora + timedelta(hours=10))
    _stock_con_envio(2, "salida", "pendiente", plazo_envio=ahora + timedelta(days=3))           # aún hay tiempo
    _stock_con_envio(3, "salida", "enviado", plazo_envio=ahora - timedelta(hours=1))            # ya enviado
    _, sinconf = _stock_con_envio(4, "salida", "entregado", entregado_en=ahora - timedelta(hours=50))
    _stock_con_envio(5, "salida", "entregado", entregado_en=ahora - timedelta(hours=20))         # aún no
    _stock_con_envio(6, "salida", "confirmado", entregado_en=ahora - timedelta(days=4),
                     confirmado_en=ahora - timedelta(days=3))
    _, tarde = _stock_con_envio(7, "entrada", "en_transito", comprado_en=ahora - timedelta(days=6),
                                transportista="Correos", seguimiento="PQ123")
    _stock_con_envio(8, "entrada", "enviado", comprado_en=ahora - timedelta(days=2))             # aún no
    _stock_con_envio(9, "entrada", "entregado", comprado_en=ahora - timedelta(days=9))           # ya llegó
    assert crear_avisos_envios() == 3
    assert crear_avisos_envios() == 0                                  # sin repetir
    a = avisos("envio")
    assert sorted(x["datos"]["caso"] for x in a) == sorted([f"plazo:{plazo}", f"sin_confirmar:{sinconf}",
                                                            f"entrada_tarde:{tarde}"])
    t = {x["datos"]["caso"].split(":")[0]: x for x in a}
    assert t["plazo"]["titulo"] == "Envía hoy: Switch OLED blanca"
    assert "seguimiento Correos PQ123" in t["entrada_tarde"]["cuerpo"] and "hace 6 días" in t["entrada_tarde"]["cuerpo"]
    for x in a:
        print("\nAVISO ENVÍO:", x["titulo"], "|", x["cuerpo"])


def test_plazo_pasado_y_sin_tabla(monkeypatch):
    from segundea.avisos import envios
    ahora = _ahora()
    _stock_con_envio(1, "salida", "preparando", plazo_envio=ahora - timedelta(hours=2))
    assert envios.crear_avisos_envios() == 1
    assert avisos("envio")[0]["titulo"].startswith("Plazo de envío PASADO")
    monkeypatch.setattr(envios, "hay_envios", lambda c: False)          # antes de la migración 110
    assert envios.crear_avisos_envios() == 0


def test_resumen_con_envios_y_a_la_venta():
    from segundea.avisos.resumen import construir
    ahora = _ahora()
    _stock_con_envio(1, "salida", "pendiente", plazo_envio=ahora + timedelta(days=2))
    _stock_con_envio(2, "entrada", "en_transito")
    _stock_con_envio(3, "entrada", "incidencia")
    _stock_con_envio(4, "entrada", "entregado", stock_estado="publicado", precio_publicado=299)
    _stock_con_envio(5, "entrada", "entregado", stock_estado="fotos")
    titulo, cuerpo, datos = construir(ahora)
    assert datos["envios"] == {"por_enviar": 1, "en_camino_a_mi": 1, "incidencias": 1, "sin_confirmar": 0}
    assert datos["a_la_venta"] == {"n": 2, "valor": 554.0}             # 299 publicado + 255 de coste
    assert "A la venta: 2 artículos · 554 € (1 con fotos, sin publicar)" in cuerpo
    assert "Envíos: 1 por enviar · 1 de camino a mí · 0 sin confirmar · 1 incidencias" in cuerpo
    print("\nRESUMEN CON ENVÍOS:\n" + titulo + "\n" + cuerpo)


# ───────────── contabilidad (Ampliación 9/11 b) ─────────────
def test_plazos_trimestrales():
    from segundea.avisos.fiscal import trimestre_pendiente
    from datetime import date
    assert trimestre_pendiente(date(2026, 4, 9)) is None
    assert trimestre_pendiente(date(2026, 4, 10)) == (2026, 1, date(2026, 4, 20))
    assert trimestre_pendiente(date(2026, 7, 20)) == (2026, 2, date(2026, 7, 20))
    assert trimestre_pendiente(date(2026, 10, 15)) == (2026, 3, date(2026, 10, 20))
    assert trimestre_pendiente(date(2027, 1, 20)) == (2026, 4, date(2027, 1, 30))
    assert trimestre_pendiente(date(2027, 1, 31)) is None
    assert trimestre_pendiente(date(2026, 12, 1)) is None


def test_aviso_plazo_sin_y_con_contabilidad(monkeypatch):
    from segundea.avisos.fiscal import crear_avisos_fiscales
    monkeypatch.setitem(sys.modules, "segundea.contabilidad", None)          # simula que no hay contabilidad
    monkeypatch.delattr(sys.modules["segundea"], "contabilidad", raising=False)   # si otra prueba ya lo cargó
    assert crear_avisos_fiscales(datetime(2030, 10, 12, 9, 0, tzinfo=MADRID)) == 1
    assert crear_avisos_fiscales(datetime(2030, 10, 19, 9, 0, tzinfo=MADRID)) == 0   # sin repetir
    a = avisos("contabilidad")[0]
    assert a["titulo"] == "Impuestos del 3T 2030: el plazo acaba en 8 días"
    assert "Orientativo" not in a["cuerpo"] and a["datos"]["caso"] == "plazo:2030T3"
    llamadas = []
    mod = types.ModuleType("segundea.contabilidad")

    def trimestre(anio, t):
        llamadas.append((anio, t))
        return {"m303": {"resultado": 123.4}, "m130": {"pago": 56}}
    mod.trimestre = trimestre
    monkeypatch.setitem(sys.modules, "segundea.contabilidad", mod)
    assert crear_avisos_fiscales(datetime(2031, 1, 29, 9, 0, tzinfo=MADRID)) == 1
    b = avisos("contabilidad")[-1]
    assert llamadas == [(2030, 4)]
    assert b["titulo"] == "Impuestos del 4T 2030: el plazo acaba mañana"
    assert "303 → 123,4 € · 130 → 56 €" in b["cuerpo"]
    print("\nAVISOS PLAZO:\n" + a["titulo"] + " | " + a["cuerpo"] + "\n" + b["titulo"] + " | " + b["cuerpo"])


def _venta(precio, plataforma="wallapop", n=1):
    with conn() as c:
        for _ in range(n):
            c.execute("""insert into stock(titulo, estado, precio_compra, precio_venta, vendido_en, plataformas)
                         values ('test-dac7', 'vendido', 10, %s, '2031-03-01 12:00+01', %s::jsonb)""",
                      (precio, json.dumps([{"plataforma": plataforma}])))


def test_avisos_dac7_80_y_100(monkeypatch):
    from segundea.avisos.fiscal import crear_avisos_fiscales
    monkeypatch.setitem(sys.modules, "segundea.contabilidad", None)
    monkeypatch.delattr(sys.modules["segundea"], "contabilidad", raising=False)
    dia = datetime(2031, 6, 1, 12, 0, tzinfo=MADRID)                     # fuera de plazos trimestrales
    _venta(50, n=23)
    _venta(30, plataforma="vinted", n=3)
    assert crear_avisos_fiscales(dia) == 0                               # 23/30 = 77 %
    _venta(500)                                                          # 24 ventas (80 %), 1.650 € (82 %)
    assert crear_avisos_fiscales(dia) == 2
    assert crear_avisos_fiscales(dia) == 0                               # sin repetir
    _venta(50, n=6)                                                      # 30 ventas → 100 %
    assert crear_avisos_fiscales(dia) == 1
    casos = sorted(a["datos"]["caso"] for a in avisos("contabilidad"))
    assert casos == ["dac7:2031:wallapop:importe:80", "dac7:2031:wallapop:ventas:100", "dac7:2031:wallapop:ventas:80"]
    for a in avisos("contabilidad"):
        print("\nAVISO DAC7:", a["titulo"], "|", a["cuerpo"])
