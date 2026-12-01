"""Pruebas de la API (segundea.api) con TestClient contra una base de pruebas (segundea_api).
Los módulos de otros agentes (acciones, tareas, mercado, negociador, asistente) se sustituyen por stubs
en sys.modules; poner None en sys.modules simula que el módulo aún no existe.

    DATABASE_URL=postgresql://segundea:...@127.0.0.1:5442/segundea_api PYTHONPATH=. pytest tests/test_api.py
"""
import datetime as dt
import json
import sys
import time
import types
import uuid

import pytest
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from segundea import config
from segundea.db import conn

TOKEN = "token-de-prueba-123"
H = {"Authorization": f"Bearer {TOKEN}"}
MADRID = dt.timezone(dt.timedelta(hours=1))  # noviembre: CET


# ───────────── base de pruebas ─────────────
def _nombre_base() -> str:
    return config.DATABASE_URL.rsplit("/", 1)[-1].split("?")[0]


@pytest.fixture(scope="module", autouse=True)
def base():
    if not (_nombre_base().startswith("segundea_api") or _nombre_base().endswith("_test")):
        pytest.exit(f"Estas pruebas borran tablas: solo contra segundea_api*, no contra «{_nombre_base()}»")
    from segundea import migrar
    migrar.main([])
    _limpiar()
    _sembrar()
    yield
    _limpiar()


def _limpiar():
    with conn() as c:
        c.execute("""truncate oportunidades, negociaciones, stock, ventas, precios, avisos, tareas, push_tokens,
                     asistente_mensajes, salud restart identity cascade""")
        # también anuncios de otras pruebas que apunten a nuestras fichas (si comparten base)
        c.execute("""update anuncios set republicado_de = null where republicado_de like 'prueba:%%'""")
        c.execute("""delete from anuncios where id like 'prueba:%%'
                     or ficha_id in (select id from fichas where clave like 'prueba|%%')""")
        c.execute("delete from fichas where clave like 'prueba|%%'")
        c.execute("update arreglos set se_hacer = false, activo = true, coste_pieza = 8 where id = 'joystick_drift'")
        c.execute("""update ajustes set valor = '30' where clave = 'beneficio_min'""")
        c.execute("""update limitador set pausado_hasta = null where clave = 'wallapop'""")


AHORA = dt.datetime.now(dt.timezone.utc)


def _anuncio(c, n, ficha, grado, precio, lat, lon, envio=True, estado="activo", nicho="consolas",
             primera_vez=None, fin_en=None):
    c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, precio_inicial, ciudad,
                   lat, lon, envio, imagenes, url, publicado_en, primera_vez, estado, fin_en, ficha_id, grado,
                   extras, normalizado_en)
                 values (%s,'wallapop',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,'{"mandos":1}',now())""",
              (f"prueba:{n}", str(n), nicho, f"Prueba {n} {ficha['nombre']}", precio, precio,
               "Barcelona" if lat and lat > 41 else "Madrid", lat, lon, envio,
               json.dumps([f"https://cdn.example/foto{n}.jpg"]), f"https://es.wallapop.com/item/prueba-{n}",
               AHORA - dt.timedelta(hours=n), primera_vez or AHORA, estado, fin_en, ficha["id"], grado))


def _sembrar():
    with conn() as c:
        ps5 = c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre)
                           values ('prueba|consolas|sony|ps5|digital','consolas','sony','ps5','digital',
                                   'PS5 Digital Prueba') returning id, nombre""").fetchone()
        ip13 = c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre)
                            values ('prueba|moviles|apple|iphone-13|128gb','moviles','apple','iphone-13','128gb',
                                    'iPhone 13 128GB Prueba') returning id, nombre""").fetchone()
        # 1-3 PS5 en Barcelona (a mano), 4 en Madrid (lejos, con envío), 5 iPhone sin envío en Barcelona
        _anuncio(c, 1, ps5, "B", 250, 41.39, 2.17)
        _anuncio(c, 2, ps5, "B", 280, 41.40, 2.15)
        _anuncio(c, 3, ps5, "D", 180, 41.38, 2.18)
        _anuncio(c, 4, ps5, "B", 240, 40.4168, -3.7038)
        _anuncio(c, 5, ip13, "A", 300, 41.39, 2.17, envio=False, nicho="moviles")
        # vendidos (comparables / ventas)
        for n in range(6, 9):
            _anuncio(c, n, ps5, "B", 320 + n, 41.39, 2.17, estado="vendido",
                     primera_vez=AHORA - dt.timedelta(days=12), fin_en=AHORA - dt.timedelta(days=n))
            c.execute("""insert into ventas (anuncio_id, ficha_id, grado, precio, peso, motivo, dias, fecha)
                         values (%s,%s,'B',%s,0.9,'vendido',5,%s)""",
                      (f"prueba:{n}", ps5["id"], 320 + n, AHORA - dt.timedelta(days=n)))
        for d in range(3):
            c.execute("""insert into precios (ficha_id, grado, fecha, mediana, p40, rapido, maximo, n_comparables,
                           ventas_mes, dias_mediana, activos, confianza)
                         values (%s,'B',current_date - %s, %s, %s, 290, 345, 22, 21.4, 6, 30, 'alta')""",
                      (ps5["id"], d, 315 - d, 305 - d))

        def op(n, via, compra, venta, ben, rent, riesgo, nota, dias, estado="nueva"):
            c.execute("""insert into oportunidades (anuncio_id, via, arreglo_id, precio_compra, precio_venta, costes,
                           beneficio, rentabilidad, dias_venta, prob_14d, riesgo, nota, apertura, maximo, desglose, estado)
                         values (%s,%s,%s,%s,%s,10,%s,%s,%s,0.8,%s,%s,%s,%s,%s::jsonb,%s)""",
                      (f"prueba:{n}", via, "joystick_drift" if via == "B" else None, compra, venta, ben, rent, dias,
                       riesgo, nota, compra - 30, compra - 5, json.dumps({"elegida": via}), estado))
        op(1, "A", 250, 315, 45, 0.18, "bajo", 82, 6)
        op(2, "A", 280, 315, 15, 0.05, "medio", 40, 9)
        op(3, "B", 180, 300, 90, 0.48, "alto", 75, 12)
        op(4, "A", 240, 315, 60, 0.25, "bajo", 88, 4)
        op(5, "A", 300, 420, 80, 0.26, "medio", 70, 3, estado="descartada")

        neg = c.execute("""insert into negociaciones (anuncio_id, estado, apertura, maximo, precio_actual, mensajes)
                           values ('prueba:1','ofertado',220,245,250,%s::jsonb) returning id""",
                        (json.dumps([{"de": "bot", "texto": "Hola, ¿lo dejarías en 220?", "en": "x",
                                      "enviado": False}]),)).fetchone()
        c.execute("""insert into negociaciones (anuncio_id, estado, apertura, maximo) values
                     ('prueba:2','cerrada',250,270)""")
        # stock: dos vendidos este mes, uno el mes pasado, uno en casa
        este_mes = dt.datetime.now(MADRID).replace(day=1, hour=12, minute=0, second=0, microsecond=0)
        mes_pasado = (este_mes - dt.timedelta(days=3)).replace(day=10)
        c.execute("""insert into stock (anuncio_id, ficha_id, titulo, grado, estado, comprado_en, precio_compra,
                       coste_envio, coste_arreglo, beneficio_estimado, vendido_en, precio_venta, comision, envio_venta)
                     values
                     ('prueba:6',%(p)s,'PS5 vendida 1','B','vendido',%(m)s,200,7,0,50,%(m)s,300,0,0),
                     ('prueba:7',%(p)s,'PS5 vendida 2','B','vendido',%(m)s,250,7,8,40,%(m)s,300,0,5),
                     ('prueba:8',%(p)s,'PS5 mes pasado','B','vendido',%(mp)s,200,0,0,30,%(mp)s,260,0,0),
                     (null,%(i)s,'iPhone en casa','A','en_casa',%(m)s,310,5,0,60,null,null,0,0)""",
                  {"p": ps5["id"], "i": ip13["id"], "m": este_mes, "mp": mes_pasado})
        c.execute("""insert into avisos (tipo, titulo, leido) values ('chollo','PS5 a 250',false),
                     ('sistema','Freno',true), ('trato','Contraoferta',false)""")
        c.execute("""insert into salud (componente, ultimo_ok, ultimo_error, error) values
                     ('radar', now() - interval '20 seconds', null, null),
                     ('motor', now() - interval '2 hours', null, null),
                     ('tareas', now() - interval '10 seconds', now(), 'falló algo')""")
        conv = uuid.uuid4()
        c.execute("""insert into asistente_mensajes (conversacion, rol, contenido) values
                     (%s,'user','[{"type":"text","text":"¿Qué tal la PS5?"}]'),
                     (%s,'assistant','[{"type":"text","text":"Bien: "},{"type":"tool_use","id":"x","name":"y","input":{}},{"type":"text","text":"315 €"}]')""",
                  (conv, conv))
    DATOS.update(ps5=ps5["id"], ip13=ip13["id"], neg=neg["id"], conv=str(conv))


DATOS: dict = {}


# ───────────── stubs de los módulos de otros agentes ─────────────
def _modulo(nombre, **attrs):
    m = types.ModuleType(f"segundea.{nombre}")
    for k, v in attrs.items():
        setattr(m, k, v)
    return m


class LimiteSuperado(Exception):
    def __init__(self, seg):
        super().__init__(f"Demasiados botones: espera {seg} s")
        self.reintentar_en_seg = seg


LLAMADAS: list = []


def _crear_tarea(tipo, params):
    LLAMADAS.append((tipo, params))
    if params.get("nicho") == "lego":
        raise LimiteSuperado(321)
    with conn() as c:
        return c.execute("insert into tareas (tipo, params) values (%s, %s::jsonb) returning id",
                         (tipo, json.dumps(params))).fetchone()["id"]


def _aplicar_accion(anuncio_id, accion, precio=None, origen="web"):
    LLAMADAS.append(("accion", anuncio_id, accion, precio, origen))
    if precio and precio > 400:
        raise ValueError("Pasa del tope por artículo (400 €)")
    estado = {"comprar": "aprobada", "negociar": "negociando", "ofertar": "negociando",
              "descartar": "descartada", "vista": "vista"}[accion]
    with conn() as c:
        c.execute("update oportunidades set estado=%s where anuncio_id=%s", (estado, anuncio_id))
    return {"ok": True, "estado": estado, "negociacion_id": 7 if accion in ("negociar", "ofertar") else None,
            "stock_id": None}


def _estimar(ficha_id, grado, extras=None):
    return {"precio": 315, "rango": [290, 345], "rapido": 290, "maximo": 345, "confianza": "alta",
            "n_comparables": 3, "ventas_mes": 21.4, "dias_mediana": 6, "tendencia": -0.02, "curva": [],
            "ajustes_aplicados": {}, "comparables": ["prueba:8", "prueba:6"], "grado": grado}


def _siguiente_mensaje(neg_id, texto_vendedor=None):
    return {"texto": "Te ofrezco 230 y lo recojo hoy", "estado": "contraoferta", "precio": 230,
            "pasar_a_humano": False}


@pytest.fixture
def modulos(monkeypatch):
    """Todos los módulos presentes (stubs) salvo el asistente."""
    monkeypatch.setitem(sys.modules, "segundea.acciones", _modulo("acciones", aplicar_accion=_aplicar_accion))
    monkeypatch.setitem(sys.modules, "segundea.tareas", _modulo("tareas", crear_tarea=_crear_tarea,
                                                                 LimiteSuperado=LimiteSuperado))
    monkeypatch.setitem(sys.modules, "segundea.mercado", _modulo("mercado", estimar=_estimar))
    monkeypatch.setitem(sys.modules, "segundea.negociador", _modulo("negociador",
                                                                     siguiente_mensaje=_siguiente_mensaje))
    LLAMADAS.clear()


@pytest.fixture
def sin_modulos(monkeypatch):
    for n in ("acciones", "tareas", "mercado", "negociador", "asistente"):
        monkeypatch.setitem(sys.modules, f"segundea.{n}", None)


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    monkeypatch.setitem(sys.modules, "segundea.asistente", None)
    monkeypatch.setenv("SEGUNDEA_WEB_DIST", str(tmp_path / "no-hay-web"))
    from segundea.api.app import crear_app
    with TestClient(crear_app(latido_seg=0.2)) as c:
        yield c


# ───────────── auth ─────────────
def test_salud_sin_token_y_retrasos(cliente):
    time.sleep(0.3)   # deja latir a la API
    r = cliente.get("/api/salud")
    assert r.status_code == 200
    d = r.json()
    comp = {x["componente"]: x for x in d["componentes"]}
    assert comp["api"]["ok"] and comp["api"]["retraso_seg"] <= 2
    assert comp["radar"]["ok"] and 15 <= comp["radar"]["retraso_seg"] <= 60
    assert not comp["motor"]["ok"] and comp["motor"]["retraso_seg"] >= 7000
    assert not comp["tareas"]["ok"] and comp["tareas"]["error_vigente"] and comp["tareas"]["error"] == "falló algo"
    assert d["ok"] is False
    assert d["actualizado_hace_seg"] <= 60   # margen: servidor de casa cargado


@pytest.mark.parametrize("cab", [None, "Bearer malo", "Basic " + TOKEN, "Bearer ", TOKEN])
def test_auth_rechaza(cliente, cab):
    r = cliente.get("/api/resumen", headers={"Authorization": cab} if cab else {})
    assert r.status_code == 401
    assert "error" in r.json() and r.headers["www-authenticate"] == "Bearer"


def test_auth_cubre_rutas_inexistentes_y_cuerpo_roto(cliente):
    assert cliente.get("/api/no-existe").status_code == 401
    r = cliente.post("/api/tasar", content="{roto", headers={"Content-Type": "application/json"})
    assert r.status_code == 401
    r = cliente.get("/api/no-existe", headers=H)
    assert r.status_code == 404 and r.json() == {"error": "Esa ruta de la API no existe"}


def test_token_vacio_rechaza_todo(cliente, monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", "")
    for cab in ({}, {"Authorization": "Bearer "}, {"Authorization": "Bearer cualquiera"}):
        r = cliente.get("/api/ajustes", headers=cab)
        assert r.status_code == 503 and "token" in r.json()["error"].lower()
    assert cliente.get("/api/salud").status_code == 200


def test_cors_preflight_y_cabeceras(cliente):
    r = cliente.options("/api/resumen", headers={"Origin": "http://localhost:8081",
                                                 "Access-Control-Request-Method": "GET",
                                                 "Access-Control-Request-Headers": "authorization"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "*"
    r = cliente.get("/api/resumen", headers={"Origin": "http://localhost:8081"})
    assert r.status_code == 401 and r.headers["access-control-allow-origin"] == "*"


# ───────────── resumen ─────────────
def test_resumen(cliente):
    d = cliente.get("/api/resumen", headers=H).json()
    # este mes: 300-207-0.. ver test_cuentas; 2 vendidos
    assert d["mes"]["vendidos"] == 2
    assert d["mes"]["invertido"] == pytest.approx(207 + 265 + 315)
    assert d["capital"]["en_stock"] == 315
    assert d["capital"]["disponible"] == pytest.approx(1500 - 787)
    assert d["hoy"]["oportunidades"] == 4 and d["hoy"]["nuevas"] == 4
    assert d["hoy"]["anuncios_nuevos"] >= 5
    assert d["negociaciones_activas"] == 1 and d["avisos_sin_leer"] == 2
    assert d["ultima_actualizacion"].endswith(("+01:00", "+02:00"))


# ───────────── oportunidades ─────────────
def _ids(r):
    assert r.status_code == 200, r.text
    return [x["anuncio_id"] for x in r.json()["items"]]


def test_oportunidades_por_defecto(cliente):
    r = cliente.get("/api/oportunidades?orden=nota", headers=H)
    d = r.json()
    assert d["total"] == 4
    assert _ids(r) == ["prueba:4", "prueba:1", "prueba:3", "prueba:2"]   # nota desc; la descartada no sale
    x = d["items"][0]
    for k in ("titulo", "foto", "url", "nicho", "ficha_nombre", "grado", "ciudad", "envio", "publicado_en",
              "distancia_km", "beneficio", "desglose", "nota"):
        assert k in x
    assert x["distancia_km"] > 400 and x["ficha_nombre"] == "PS5 Digital Prueba"


@pytest.mark.parametrize("q,esperado", [
    ("via=B", ["prueba:3"]),
    ("min_beneficio=50&orden=nota", ["prueba:4", "prueba:3"]),
    ("min_rentabilidad=0.2&orden=nota", ["prueba:4", "prueba:3"]),
    ("max_precio=250&orden=nota", ["prueba:4", "prueba:1", "prueba:3"]),
    ("riesgo=bajo,alto&orden=nota", ["prueba:4", "prueba:1", "prueba:3"]),
    ("mano=true&orden=nota", ["prueba:1", "prueba:3", "prueba:2"]),
    ("envio=false&estado=todas", ["prueba:5"]),
    ("nicho=moviles&estado=descartada", ["prueba:5"]),
    ("orden=beneficio", ["prueba:3", "prueba:4", "prueba:1", "prueba:2"]),
    ("", ["prueba:3", "prueba:4", "prueba:1", "prueba:2"]),        # 13/11: por defecto, de más a menos beneficio
    ("orden=rentabilidad", ["prueba:3", "prueba:4", "prueba:1", "prueba:2"]),
    ("orden=dias", ["prueba:4", "prueba:1", "prueba:2", "prueba:3"]),
    ("orden=recientes", ["prueba:1", "prueba:2", "prueba:3", "prueba:4"]),
    ("estado=todas&orden=nota&limit=2&offset=1", ["prueba:1", "prueba:3"]),
])
def test_oportunidades_filtros(cliente, q, esperado):
    assert _ids(cliente.get(f"/api/oportunidades?{q}", headers=H)) == esperado


def test_oportunidades_paginacion_total(cliente):
    d = cliente.get("/api/oportunidades?limit=1&offset=10", headers=H).json()
    assert d["total"] == 4 and d["items"] == []


@pytest.mark.parametrize("q", ["riesgo=altisimo", "via=C", "orden=precio", "limit=0", "limit=500",
                               "estado=nueva,rara", "envio=quizas", "offset=-1"])
def test_oportunidades_errores(cliente, q):
    r = cliente.get(f"/api/oportunidades?{q}", headers=H)
    assert r.status_code == 422 and isinstance(r.json()["error"], str)


def test_oportunidad_detalle_con_mercado(cliente, modulos):
    d = cliente.get("/api/oportunidades/prueba:1", headers=H).json()
    assert d["anuncio"]["id"] == "prueba:1" and "raw" not in d["anuncio"]
    assert d["mercado"]["precio"] == 315 and d["mercado_error"] is None
    assert [x["id"] for x in d["comparables"]] == ["prueba:8", "prueba:6"]
    assert set(d["comparables"][0]) == {"id", "titulo", "precio", "foto", "url", "estado", "grado", "ciudad",
                                        "publicado_en"}


def test_oportunidad_detalle_sin_mercado(cliente, sin_modulos):
    r = cliente.get("/api/oportunidades/prueba:1", headers=H)
    assert r.status_code == 200
    d = r.json()
    assert d["mercado"] is None and "mercado" in d["mercado_error"]
    assert {x["id"] for x in d["comparables"]} >= {"prueba:6", "prueba:7", "prueba:8"}   # misma ficha y grado


def test_oportunidad_no_existe(cliente):
    r = cliente.get("/api/oportunidades/prueba:999", headers=H)
    assert r.status_code == 404 and r.json()["error"]


def test_accion(cliente, modulos):
    r = cliente.post("/api/oportunidades/prueba:2/accion", headers=H, json={"accion": "ofertar", "precio": 255})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "estado": "negociando", "negociacion_id": 7, "stock_id": None}
    assert LLAMADAS[-1] == ("accion", "prueba:2", "ofertar", 255, "web")
    r = cliente.post("/api/oportunidades/prueba:2/accion", headers=H, json={"accion": "vista"})
    assert r.json()["estado"] == "vista"


def test_accion_errores(cliente, modulos):
    p = "/api/oportunidades/prueba:2/accion"
    assert cliente.post(p, headers=H, json={"accion": "robar"}).status_code == 422
    r = cliente.post(p, headers=H, json={"accion": "ofertar"})
    assert r.status_code == 422 and "precio" in r.json()["error"]
    assert cliente.post(p, headers=H, json={"accion": "comprar", "precio": -3}).status_code == 422
    r = cliente.post(p, headers=H, json={"accion": "comprar", "precio": 450})
    assert r.status_code == 409 and "tope" in r.json()["error"]
    assert cliente.post("/api/oportunidades/prueba:999/accion", headers=H,
                        json={"accion": "descartar"}).status_code == 404


def test_accion_sin_modulo_503(cliente, sin_modulos):
    r = cliente.post("/api/oportunidades/prueba:2/accion", headers=H, json={"accion": "descartar"})
    assert r.status_code == 503 and "acciones" in r.json()["error"]


# ───────────── mercado ─────────────
def test_fichas_lista_y_busqueda(cliente):
    d = cliente.get("/api/mercado/fichas?q=ps5 prueba", headers=H).json()
    assert d["items"][0]["nombre"] == "PS5 Digital Prueba"
    b = d["items"][0]["grados"]["B"]
    assert b["precio"] == 315 and b["confianza"] == "alta" and b["activos"] == 30
    d = cliente.get("/api/mercado/fichas?nicho=moviles&q=iphone", headers=H).json()
    assert [x["nombre"] for x in d["items"]] == ["iPhone 13 128GB Prueba"]
    assert cliente.get("/api/mercado/fichas", params={"q": "100%_raro"}, headers=H).json()["items"] == []
    assert cliente.get("/api/mercado/fichas?limit=1000", headers=H).status_code == 422


def test_ficha_detalle(cliente, modulos):
    d = cliente.get(f"/api/mercado/fichas/{DATOS['ps5']}", headers=H).json()
    assert d["ficha"]["clave"].startswith("prueba|")
    assert set(d["grados"]) == {"A", "B", "C", "D"} and d["grados"]["B"]["precio"] == 315
    assert len(d["serie"]) == 3 and {"fecha", "grado", "mediana", "ventas_mes", "activos"} <= set(d["serie"][0])
    assert {x["id"] for x in d["activos"]} == {"prueba:1", "prueba:2", "prueba:3", "prueba:4"}


def test_ficha_detalle_sin_mercado_usa_precios(cliente, sin_modulos):
    d = cliente.get(f"/api/mercado/fichas/{DATOS['ps5']}", headers=H).json()
    assert list(d["grados"]) == ["B"] and d["grados"]["B"]["fuente"] == "precios"
    assert "mercado" in d["mercado_error"]


def test_ficha_ventas(cliente):
    d = cliente.get(f"/api/mercado/fichas/{DATOS['ps5']}/ventas?grado=B", headers=H).json()
    assert [x["anuncio_id"] for x in d["items"]] == ["prueba:6", "prueba:7", "prueba:8"]
    assert {"anuncio_id", "titulo", "precio", "peso", "motivo", "dias", "fecha", "url", "foto"} <= set(d["items"][0])
    assert cliente.get(f"/api/mercado/fichas/{DATOS['ps5']}/ventas?grado=A", headers=H).json()["items"] == []
    assert cliente.get(f"/api/mercado/fichas/{DATOS['ps5']}/ventas?grado=Z", headers=H).status_code == 422
    assert cliente.get("/api/mercado/fichas/999999/ventas", headers=H).status_code == 404
    assert cliente.get("/api/mercado/fichas/abc", headers=H).status_code == 422


# ───────────── tareas y límites ─────────────
def test_actualizar_y_tarea(cliente, modulos):
    r = cliente.post("/api/actualizar", headers=H, json={"tipo": "ficha", "id": DATOS["ps5"]})
    assert r.status_code == 200
    tid = r.json()["tarea_id"]
    assert LLAMADAS[-1] == ("actualizar_ficha", {"ficha_id": DATOS["ps5"]})
    t = cliente.get(f"/api/tareas/{tid}", headers=H).json()
    assert t["id"] == tid and t["tipo"] == "actualizar_ficha" and t["estado"] == "pendiente"
    assert {"progreso", "resultado", "error"} <= set(t)
    r = cliente.post("/api/actualizar", headers=H, json={"tipo": "nicho", "id": "consolas"})
    assert r.status_code == 200 and LLAMADAS[-1] == ("actualizar_nicho", {"nicho": "consolas"})


def test_actualizar_429(cliente, modulos):
    r = cliente.post("/api/actualizar", headers=H, json={"tipo": "nicho", "id": "lego"})
    assert r.status_code == 429
    assert r.json()["reintentar_en_seg"] == 321 and "espera" in r.json()["error"]


def test_actualizar_errores(cliente, modulos):
    assert cliente.post("/api/actualizar", headers=H, json={"tipo": "ficha", "id": 999999}).status_code == 404
    assert cliente.post("/api/actualizar", headers=H, json={"tipo": "ficha", "id": "ps5"}).status_code == 422
    assert cliente.post("/api/actualizar", headers=H, json={"tipo": "nicho", "id": "coches"}).status_code == 422
    assert cliente.post("/api/actualizar", headers=H, json={"tipo": "todo"}).status_code == 422
    assert cliente.get("/api/tareas/999999", headers=H).status_code == 404


def test_tasar(cliente, modulos):
    r = cliente.post("/api/tasar", headers=H, json={"texto": "ps5 digital con 2 mandos"})
    assert r.status_code == 200 and LLAMADAS[-1] == ("tasar", {"texto": "ps5 digital con 2 mandos"})
    r = cliente.post("/api/tasar", headers=H, json={"texto": "", "foto_base64": "aGVsbG8="})
    assert r.status_code == 200 and LLAMADAS[-1][1]["foto_base64"] == "aGVsbG8="
    r = cliente.post("/api/tasar", headers=H, json={"texto": "x"})
    assert r.status_code == 422 and "foto" in r.json()["error"]


def test_tareas_sin_modulo_503(cliente, sin_modulos):
    r = cliente.post("/api/tasar", headers=H, json={"texto": "ps5 digital"})
    assert r.status_code == 503 and "tareas" in r.json()["error"]
    r = cliente.post("/api/actualizar", headers=H, json={"tipo": "nicho", "id": "consolas"})
    assert r.status_code == 503


def test_limites(cliente, modulos):
    cliente.post("/api/tasar", headers=H, json={"texto": "iphone 13"})
    d = cliente.get("/api/limites", headers=H).json()
    assert d["botones"]["limite_hora"] == 20 and d["botones"]["usados_hora"] >= 1
    assert 0 <= d["wallapop"]["tokens"] <= d["wallapop"].get("capacidad", 15) and d["wallapop"]["pausado_hasta"] is None
    with conn() as c:
        c.execute("update limitador set pausado_hasta = now() + interval '10 minutes' where clave='wallapop'")
    assert cliente.get("/api/limites", headers=H).json()["wallapop"]["pausado_hasta"] is not None


# ───────────── negociaciones ─────────────
def test_negociaciones_lista(cliente):
    d = cliente.get("/api/negociaciones", headers=H).json()
    assert len(d["items"]) == 2
    x = next(i for i in d["items"] if i["id"] == DATOS["neg"])
    assert x["titulo"].startswith("Prueba 1") and x["foto"] and x["ultimo_mensaje"]["de"] == "bot"
    for k in ("estado", "modo", "apertura", "maximo", "precio_actual", "actualizada_en"):
        assert k in x
    assert len(cliente.get("/api/negociaciones?estado=cerrada", headers=H).json()["items"]) == 1
    assert len(cliente.get("/api/negociaciones?estado=activas", headers=H).json()["items"]) == 1
    assert cliente.get("/api/negociaciones?estado=rara", headers=H).status_code == 422


def test_negociacion_flujo(cliente, modulos):
    n = DATOS["neg"]
    d = cliente.get(f"/api/negociaciones/{n}", headers=H).json()
    assert d["anuncio"]["id"] == "prueba:1" and len(d["mensajes"]) == 1
    d = cliente.post(f"/api/negociaciones/{n}/aprobar_mensaje", headers=H).json()
    assert d["mensajes"][0]["aprobado"] is True and d["mensajes"][0]["enviado"] is False
    assert cliente.post(f"/api/negociaciones/{n}/aprobar_mensaje", headers=H).status_code == 409
    d = cliente.post(f"/api/negociaciones/{n}/mensaje", headers=H, json={"texto": "Menos de 240 no",
                                                                          "de": "vendedor"}).json()
    assert [m["de"] for m in d["mensajes"]] == ["bot", "vendedor", "bot"]
    assert d["mensajes"][-1]["texto"] == "Te ofrezco 230 y lo recojo hoy" and d["estado"] == "contraoferta"
    assert d["precio_actual"] == 230 and d["propuesta"]["precio"] == 230
    d = cliente.post(f"/api/negociaciones/{n}/mensaje", headers=H, json={"texto": "Vale, 235", "de": "pau"}).json()
    assert d["mensajes"][-1]["de"] == "pau"
    assert cliente.post(f"/api/negociaciones/{n}/tomar", headers=H).json()["estado"] == "humano"


def test_negociacion_vendedor_sin_negociador_503(cliente, sin_modulos):
    r = cliente.post(f"/api/negociaciones/{DATOS['neg']}/mensaje", headers=H, json={"texto": "hola", "de": "vendedor"})
    assert r.status_code == 503 and "negociador" in r.json()["error"]


def test_negociacion_errores_y_cancelar(cliente):
    assert cliente.get("/api/negociaciones/999999", headers=H).status_code == 404
    p = f"/api/negociaciones/{DATOS['neg']}/mensaje"
    assert cliente.post(p, headers=H, json={"texto": "hola", "de": "bot"}).status_code == 422
    assert cliente.post(p, headers=H, json={"texto": "", "de": "pau"}).status_code == 422
    with conn() as c:
        c.execute("update oportunidades set estado='negociando' where anuncio_id='prueba:1'")
    d = cliente.post(f"/api/negociaciones/{DATOS['neg']}/cancelar", headers=H).json()
    assert d["estado"] == "cancelada"
    with conn() as c:
        assert c.execute("select estado from oportunidades where anuncio_id='prueba:1'").fetchone()["estado"] == "vista"
        c.execute("update oportunidades set estado='nueva' where anuncio_id='prueba:1'")
        c.execute("update negociaciones set estado='ofertado' where id=%s", (DATOS["neg"],))
    cerrada = next(i["id"] for i in cliente.get("/api/negociaciones?estado=cerrada", headers=H).json()["items"])
    assert cliente.post(f"/api/negociaciones/{cerrada}/cancelar", headers=H).status_code == 409
    assert cliente.post(f"/api/negociaciones/{cerrada}/mensaje", headers=H,
                        json={"texto": "hola", "de": "pau"}).status_code == 409


# ───────────── stock y cuentas ─────────────
def test_stock(cliente):
    d = cliente.get("/api/stock", headers=H).json()
    assert len(d["items"]) == 4
    vend = next(x for x in d["items"] if x["titulo"] == "PS5 vendida 1")
    # 300 - 207 - IVA REBU 21/121·(300-200)=17.36 → 75.64
    assert vend["beneficio_real"] == pytest.approx(75.64) and vend["coste_total"] == 207
    assert [x["titulo"] for x in cliente.get("/api/stock?estado=en_casa", headers=H).json()["items"]] == ["iPhone en casa"]
    assert cliente.get("/api/stock?estado=raro", headers=H).status_code == 422


def test_stock_alta_y_cambios(cliente):
    r = cliente.post("/api/stock", headers=H, json={"titulo": "Switch OLED", "precio_compra": 180,
                                                     "ficha_id": DATOS["ps5"], "coste_envio": 6, "grado": "B"})
    assert r.status_code == 201
    s = r.json()
    assert s["estado"] == "en_camino" and s["coste_total"] == 186
    r = cliente.patch(f"/api/stock/{s['id']}", headers=H, json={"estado": "publicado", "precio_publicado": 260})
    assert r.json()["publicado_en"] and r.json()["precio_publicado"] == 260
    r = cliente.patch(f"/api/stock/{s['id']}", headers=H, json={"estado": "vendido"})
    assert r.status_code == 422 and "precio_venta" in r.json()["error"]
    r = cliente.patch(f"/api/stock/{s['id']}", headers=H, json={"estado": "vendido", "precio_venta": 250,
                                                                  "fotos": ["https://x/1.jpg"]})
    d = r.json()
    assert d["vendido_en"] and d["beneficio_real"] == pytest.approx(250 - 186 - 21 / 121 * 70, abs=0.01)
    assert d["fotos"] == ["https://x/1.jpg"]
    assert cliente.patch(f"/api/stock/{s['id']}", headers=H, json={}).status_code == 422
    assert cliente.patch(f"/api/stock/{s['id']}", headers=H, json={"precio_compra": None}).status_code == 422
    assert cliente.patch("/api/stock/999999", headers=H, json={"notas": "x"}).status_code == 404
    r = cliente.post("/api/stock", headers=H, json={"titulo": "x", "precio_compra": 1, "anuncio_id": "no:existe"})
    assert r.status_code == 422 and "Referencia" in r.json()["error"]
    assert cliente.post("/api/stock", headers=H, json={"titulo": "x"}).status_code == 422
    with conn() as c:
        c.execute("delete from stock where id = %s", (s["id"],))


def test_stock_marca_oportunidad_comprada(cliente):
    with conn() as c:
        c.execute("update oportunidades set estado='aprobada' where anuncio_id='prueba:4'")
        sid = c.execute("""insert into stock (anuncio_id, titulo, precio_compra) values ('prueba:4','PS5 Madrid',240)
                           returning id""").fetchone()["id"]
    cliente.patch(f"/api/stock/{sid}", headers=H, json={"estado": "en_casa"})
    with conn() as c:
        assert c.execute("select estado from oportunidades where anuncio_id='prueba:4'").fetchone()["estado"] == "comprada"
        c.execute("update oportunidades set estado='nueva' where anuncio_id='prueba:4'")
        c.execute("delete from stock where id=%s", (sid,))


def test_cuentas(cliente):
    mes = dt.datetime.now(MADRID).strftime("%Y-%m")
    d = cliente.get(f"/api/cuentas?mes={mes}", headers=H).json()
    iva = 21 / 121 * (100 + 50)
    assert d["mes"] == mes and d["vendidos"] == 2
    assert d["ingresos"] == 600 and d["costes"] == pytest.approx(207 + 270)
    assert d["iva_rebu"] == pytest.approx(iva, abs=0.01)
    assert d["beneficio"] == pytest.approx(600 - 477 - iva, abs=0.01)
    assert d["beneficio_estimado"] == 90
    assert d["acierto_pct"] == pytest.approx(round(100 * (600 - 477 - iva) / 90, 1))
    assert d["por_nicho"] == [{**{k: d[k] for k in ("vendidos", "ingresos", "costes", "iva_rebu", "beneficio",
                                                  "beneficio_estimado", "acierto_pct")}, "nicho": "consolas"}]
    assert len(d["por_mes"]) == 12 and d["por_mes"][-1]["mes"] == mes and d["por_mes"][-2]["vendidos"] == 1
    assert d["por_mes"][-2]["beneficio"] == pytest.approx(60 - 21 / 121 * 60, abs=0.01)
    # sin IVA REBU
    with conn() as c:
        c.execute("update ajustes set valor='false' where clave='iva_rebu'")
    try:
        d = cliente.get("/api/cuentas", headers=H).json()
        assert d["iva_rebu"] == 0 and d["beneficio"] == 123
    finally:
        with conn() as c:
            c.execute("update ajustes set valor='true' where clave='iva_rebu'")
    assert cliente.get("/api/cuentas?mes=noviembre", headers=H).status_code == 422
    assert cliente.get("/api/cuentas?mes=2020-01", headers=H).json()["vendidos"] == 0


# ───────────── ajustes, arreglos, avisos, push ─────────────
def test_ajustes(cliente):
    d = cliente.get("/api/ajustes", headers=H).json()
    assert d["beneficio_min"] == 30 and d["zona"]["radio_km_mano"] == 30 and d["iva_rebu"] is True
    d = cliente.put("/api/ajustes", headers=H, json={"beneficio_min": 35}).json()
    assert d["beneficio_min"] == 35
    for cuerpo in ({"beneficio_min": "mucho"}, {"no_existe": 1}, {"iva_rebu": 1}, {"beneficio_min": -5}, {}):
        r = cliente.put("/api/ajustes", headers=H, json=cuerpo)
        assert r.status_code == 422 and r.json()["error"], cuerpo
    assert cliente.put("/api/ajustes", headers=H, json=[1, 2]).status_code == 422
    assert cliente.put("/api/ajustes", headers=H, json={"beneficio_min": 30}).json()["beneficio_min"] == 30


def test_arreglos(cliente):
    d = cliente.get("/api/arreglos", headers=H).json()
    assert any(x["id"] == "joystick_drift" for x in d["items"])
    r = cliente.patch("/api/arreglos/joystick_drift", headers=H, json={"se_hacer": True, "coste_pieza": 7.5})
    assert r.json()["se_hacer"] is True and r.json()["coste_pieza"] == 7.5
    assert cliente.patch("/api/arreglos/joystick_drift", headers=H, json={"exito": 2}).status_code == 422
    assert cliente.patch("/api/arreglos/joystick_drift", headers=H, json={}).status_code == 422
    assert cliente.patch("/api/arreglos/no_existe", headers=H, json={"activo": False}).status_code == 404


def test_avisos(cliente):
    d = cliente.get("/api/avisos", headers=H).json()
    assert d["total"] == 3 and d["sin_leer"] == 2 and d["items"][0]["titulo"]
    d = cliente.get("/api/avisos?sin_leer=true", headers=H).json()
    assert len(d["items"]) == 2
    aid = d["items"][0]["id"]
    assert cliente.post(f"/api/avisos/{aid}/leido", headers=H).json()["leido"] is True
    assert cliente.get("/api/avisos?sin_leer=true", headers=H).json()["total"] == 1
    assert cliente.post("/api/avisos/999999/leido", headers=H).status_code == 404
    with conn() as c:
        c.execute("update avisos set leido=false where id=%s", (aid,))


def test_push(cliente):
    r = cliente.post("/api/push/registrar", headers=H, json={"token": "ExponentPushToken[abc123xyz]",
                                                              "plataforma": "android"})
    assert r.json() == {"ok": True}
    assert cliente.post("/api/push/registrar", headers=H, json={"token": "ExponentPushToken[abc123xyz]",
                                                                 "plataforma": "ios"}).status_code == 200
    with conn() as c:
        assert c.execute("select plataforma from push_tokens").fetchall() == [{"plataforma": "ios"}]
    assert cliente.post("/api/push/registrar", headers=H, json={"plataforma": "android"}).status_code == 422


# ───────────── asistente ─────────────
def test_asistente_ausente(cliente):
    r = cliente.post("/api/asistente", headers=H, json={"mensaje": "hola"})
    assert r.status_code == 503 and "asistente" in r.json()["error"]
    d = cliente.get(f"/api/asistente/{DATOS['conv']}", headers=H).json()
    assert [(m["rol"], m["texto"]) for m in d["mensajes"]] == [("user", "¿Qué tal la PS5?"), ("assistant", "Bien: 315 €")]
    assert cliente.get("/api/asistente/no-es-uuid", headers=H).status_code == 422


@pytest.mark.parametrize("prefijo", ["", "/api"])
def test_asistente_montado(monkeypatch, prefijo):
    """El router del asistente se monta (con o sin /api en sus rutas) y queda detrás del token."""
    r = APIRouter()

    @r.post(prefijo + "/asistente")
    def chat(cuerpo: dict):
        def eventos():
            yield 'data: {"tipo":"texto","delta":"Hola"}\n\n'
            yield 'data: {"tipo":"fin","conversacion":"x"}\n\n'
        return StreamingResponse(eventos(), media_type="text/event-stream")

    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    monkeypatch.setitem(sys.modules, "segundea.asistente", _modulo("asistente", router=r))
    from segundea.api.app import crear_app
    with TestClient(crear_app()) as c:
        assert c.post("/api/asistente", json={"mensaje": "hola"}).status_code == 401
        resp = c.post("/api/asistente", headers=H, json={"mensaje": "hola"})
        assert resp.status_code == 200 and resp.headers["content-type"].startswith("text/event-stream")
        assert '"delta":"Hola"' in resp.text and '"tipo":"fin"' in resp.text


# ───────────── web ─────────────
def test_web_sin_compilar(cliente):
    r = cliente.get("/")
    assert r.status_code == 200 and "web/dist" in r.text and r.headers["cache-control"] == "no-cache"


def test_web_spa(monkeypatch, tmp_path, cliente):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>SPA</html>")
    (dist / "assets" / "app-1a2b.js").write_text("console.log(1)")
    (dist / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secreto.txt").write_text("no")
    monkeypatch.setenv("SEGUNDEA_WEB_DIST", str(dist))
    r = cliente.get("/")
    assert r.text == "<html>SPA</html>" and r.headers["cache-control"] == "no-cache"
    r = cliente.get("/assets/app-1a2b.js")
    assert r.text == "console.log(1)" and "immutable" in r.headers["cache-control"]
    assert "javascript" in r.headers["content-type"]
    assert cliente.get("/favicon.svg").headers["cache-control"] == "no-cache"
    assert cliente.get("/oportunidades/wallapop:123").text == "<html>SPA</html>"   # fallback SPA
    assert cliente.get("/assets/no-existe.js").status_code == 404
    assert cliente.get("/..%2fsecreto.txt").text == "<html>SPA</html>"           # nada fuera de dist
    assert cliente.head("/").status_code == 200


@pytest.mark.parametrize("bandera", ["sospecha_estafa", "modelo_dudoso", "incompleto",
                                     # 13/11 (2.ª revisión de los fiables)
                                     "revisar_descripcion", "pieza_no_original", "cuenta_reciente", "pago_fuera",
                                     "envio_fuera_wallapop"])
def test_fiables_excluye_no_fiables(cliente, bandera):
    """Auditoría 12/11: las oportunidades con sospecha de estafa, modelo dudoso o incompletas no son «fiables»."""
    with conn() as c:
        c.execute("update oportunidades set banderas = %s::jsonb where anuncio_id = 'prueba:4'", (json.dumps([bandera]),))
    try:
        assert "prueba:4" in _ids(cliente.get("/api/oportunidades", headers=H))
        assert "prueba:4" not in _ids(cliente.get("/api/oportunidades?fiables=true", headers=H))
    finally:
        with conn() as c:
            c.execute("update oportunidades set banderas = '[]'::jsonb where anuncio_id = 'prueba:4'")


# ───────────── 13/11: reputación del vendedor y anuncios que ya no existen ─────────────
def test_oportunidades_vendedor_y_filtros(cliente):
    with conn() as c:
        c.execute("delete from vendedores where id like 'tstapi%'")
        c.execute("update anuncios set vendedor_id = 'tstapi' || substr(id, 8) where id in ('prueba:1','prueba:3','prueba:4')")
        c.execute("""insert into vendedores (id, valoraciones, nota, vendidos, denuncias) values
                     ('tstapi1', 23, 4.8, 15, 0), ('tstapi3', 0, 0, 0, 0), ('tstapi4', 4, 4.2, 2, 0)""")
    try:
        d = cliente.get("/api/oportunidades?orden=nota", headers=H).json()
        por_id = {x["anuncio_id"]: x for x in d["items"]}
        assert por_id["prueba:1"]["vendedor"]["valoraciones"] == 23
        assert por_id["prueba:1"]["vendedor"]["nota"] == 4.8 and por_id["prueba:1"]["vendedor"]["vendidos"] == 15
        assert por_id["prueba:2"]["vendedor"] is None                       # aún sin datos
        assert _ids(cliente.get("/api/oportunidades?orden=nota&con_valoraciones=true", headers=H)) == \
            ["prueba:4", "prueba:1"]
        assert _ids(cliente.get("/api/oportunidades?orden=nota&con_valoraciones=false", headers=H)) == ["prueba:3"]
        assert _ids(cliente.get("/api/oportunidades?orden=nota&min_valoraciones=10", headers=H)) == ["prueba:1"]
        assert _ids(cliente.get("/api/oportunidades?orden=nota&min_nota_vendedor=4.5", headers=H)) == ["prueba:1"]
        assert cliente.get("/api/oportunidades?min_nota_vendedor=7", headers=H).status_code == 422
        assert cliente.get("/api/oportunidades?min_valoraciones=-1", headers=H).status_code == 422
    finally:
        with conn() as c:
            c.execute("update anuncios set vendedor_id = null where id like 'prueba:%'")
            c.execute("delete from vendedores where id like 'tstapi%'")


def test_oportunidades_solo_anuncios_a_la_venta(cliente):
    with conn() as c:
        c.execute("update anuncios set estado = 'desaparecido' where id = 'prueba:2'")
    try:
        assert "prueba:2" not in _ids(cliente.get("/api/oportunidades", headers=H))
        assert "prueba:2" in _ids(cliente.get("/api/oportunidades?solo_activos=false", headers=H))
        assert "prueba:2" in _ids(cliente.get("/api/oportunidades?estado=todas", headers=H))
        with conn() as c:
            c.execute("update anuncios set estado = 'reservado' where id = 'prueba:2'")
        assert "prueba:2" in _ids(cliente.get("/api/oportunidades", headers=H))
    finally:
        with conn() as c:
            c.execute("update anuncios set estado = 'activo' where id = 'prueba:2'")


@pytest.fixture
def anuncio_wallapop():
    aid = "wallapop:tstapi404"
    with conn() as c:
        c.execute("delete from anuncios where id = %s", (aid,))
        f = c.execute("select id from fichas where clave = 'prueba|consolas|sony|ps5|digital'").fetchone()
        c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, estado, ficha_id, grado,
                       primera_vez, ultima_revision, normalizado_en, url, precio_inicial)
                     values (%s,'wallapop','tstapi404','consolas','PS5 que ya no está',200,'activo',%s,'B',
                       now() - interval '3 days', now() - interval '30 minutes', now(),
                       'https://es.wallapop.com/item/tstapi404', 200)""", (aid, f["id"]))
        c.execute("""insert into oportunidades (anuncio_id, via, precio_compra, precio_venta, costes, beneficio,
                       rentabilidad, riesgo, nota, desglose, estado)
                     values (%s,'A',200,300,10,60,0.3,'bajo',80,'{}'::jsonb,'nueva')""", (aid,))
    yield aid
    with conn() as c:
        c.execute("delete from anuncios where id = %s", (aid,))


def test_detalle_revisa_si_hace_mas_de_10_min(cliente, modulos, monkeypatch, anuncio_wallapop):
    from segundea.radar import main as radar_main, wallapop
    llamadas = []

    def pedir(ruta, params=None, **k):
        llamadas.append((ruta, k.get("intentos")))
        raise wallapop.NoExiste(ruta)
    monkeypatch.setattr(wallapop, "pedir", pedir)
    monkeypatch.setattr(radar_main, "fichas_libres", lambda: (10.0, False))
    d = cliente.get(f"/api/oportunidades/{anuncio_wallapop}", headers=H).json()
    assert llamadas == [("/items/tstapi404", 1)]
    assert d["revision_al_abrir"] == "no_existe" and d["disponible"] is False
    assert d["estado_anuncio"] == "desaparecido" and d["estado"] == "caducada"
    assert anuncio_wallapop not in _ids(cliente.get("/api/oportunidades", headers=H))
    # recién revisado (< 10 min) o ya no activo: no se vuelve a pedir
    cliente.get(f"/api/oportunidades/{anuncio_wallapop}", headers=H)
    assert len(llamadas) == 1


def test_detalle_sin_turno_no_pide(cliente, modulos, monkeypatch, anuncio_wallapop):
    from segundea.radar import main as radar_main, wallapop
    monkeypatch.setattr(wallapop, "pedir", lambda *a, **k: pytest.fail("no debía pedir"))
    monkeypatch.setattr(radar_main, "fichas_libres", lambda: (0.2, False))
    d = cliente.get(f"/api/oportunidades/{anuncio_wallapop}", headers=H).json()
    assert d["revision_al_abrir"] == "sin_turno" and d["disponible"] is True
    monkeypatch.setattr(radar_main, "fichas_libres", lambda: (10.0, True))      # Wallapop frenado
    assert cliente.get(f"/api/oportunidades/{anuncio_wallapop}", headers=H).json()["revision_al_abrir"] == "sin_turno"
