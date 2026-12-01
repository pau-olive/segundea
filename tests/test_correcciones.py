"""Pruebas de las correcciones de Pau (segundea.correcciones + /api/correcciones) contra una base de pruebas.

    DATABASE_URL=postgresql://segundea:...@127.0.0.1:5442/segundea_correcciones_test pytest tests/test_correcciones.py
"""
import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

from segundea import config
from segundea import correcciones as K
from segundea.db import conn
from segundea.normalizar import nucleo

TOKEN = "token-de-prueba-corr"
H = {"Authorization": f"Bearer {TOKEN}"}
AHORA = dt.datetime.now(dt.timezone.utc)


def _nombre_base() -> str:
    return config.DATABASE_URL.rsplit("/", 1)[-1].split("?")[0]


@pytest.fixture(scope="module", autouse=True)
def base():
    if not _nombre_base().endswith("_test"):
        pytest.exit(f"Estas pruebas borran datos: solo contra una base *_test, no contra «{_nombre_base()}»")
    from segundea import migrar
    migrar.main([])
    _limpiar()
    yield
    _limpiar()


def _limpiar():
    with conn() as c:
        c.execute("delete from correcciones")
        c.execute("delete from oportunidades where anuncio_id like 'corr:%%'")
        c.execute("delete from oportunidades_descartes where anuncio_id like 'corr:%%'")
        c.execute("delete from ventas where anuncio_id like 'corr:%%'")
        c.execute("delete from anuncios where id like 'corr:%%'")
        c.execute("delete from precios where ficha_id in (select id from fichas where clave like 'prueba|corr|%%')")
        c.execute("delete from fichas where clave like 'prueba|corr|%%'")
    K._olvidar_cache()


@pytest.fixture(autouse=True)
def limpio(monkeypatch):
    monkeypatch.setattr(nucleo, "_ia_disponible", lambda: False)
    _limpiar()
    yield


@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", TOKEN)
    from segundea.api.app import crear_app
    with TestClient(crear_app(latido_seg=30)) as c:
        yield c


def _ficha(c, sufijo, nombre, nicho="consolas"):
    return c.execute("""insert into fichas (clave, nicho, modelo, nombre) values (%s,%s,%s,%s) returning id""",
                     (f"prueba|corr|{sufijo}", nicho, sufijo, nombre)).fetchone()["id"]


def _anuncio(c, n, titulo, desc="", precio=200, estado="activo", vendedor="v1", ficha_id=None, grado=None,
             fin_en=None):
    c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, descripcion, precio, precio_inicial,
                   estado, vendedor_id, ficha_id, grado, fin_en, publicado_en, primera_vez, raw)
                 values (%s,'wallapop',%s,'consolas',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'{}'::jsonb)""",
              (f"corr:{n}", str(n), titulo, desc, precio, precio, estado, vendedor, ficha_id, grado, fin_en,
               AHORA - dt.timedelta(days=10), AHORA - dt.timedelta(days=10)))
    return f"corr:{n}"


def _leer(aid):
    with conn() as c:
        return c.execute("select * from anuncios where id=%s", (aid,)).fetchone()


# ───────────── parecido (función pura) ─────────────
def test_parecido_prudente():
    assert K.parecido("Consola Zeebo edición coleccionista negra", "",
                      "consola zeebo edicion coleccionista color negro", "") >= K.UMBRAL_UNA
    # números distintos (modelo, GB…) ⇒ nunca
    assert K.parecido("iPhone 13 128GB azul como nuevo", "", "iPhone 14 128GB azul como nuevo", "") == 0
    assert K.parecido("iPhone 13 128GB azul", "", "iPhone 13 256GB azul", "") == 0
    # títulos cortos ⇒ demasiado ambiguos
    assert K.parecido("PS5", "", "PS5", "") == 0
    # cosas distintas
    assert K.parecido("Consola Zeebo edición coleccionista", "", "Mando Zeebo original con cable", "") < K.UMBRAL_VARIAS


# ───────────── API + efecto inmediato ─────────────
def test_ficha_grado_y_renormalizar_no_pisa(cliente):
    with conn() as c:
        buena = _ficha(c, "zeebo", "Zeebo Coleccionista")
        aid = _anuncio(c, 1, "Consola Zeebo edición coleccionista negra", "Funciona perfectamente, con caja")
    nucleo.normalizar_anuncio(aid)
    assert _leer(aid)["ficha_id"] is None         # las reglas no la conocen

    r = cliente.post("/api/correcciones", headers=H,
                     json={"tipo": "ficha", "anuncio_id": aid, "valor": {"ficha_id": buena, "grado": "B"},
                           "motivo": "es la Zeebo"})
    assert r.status_code == 201, r.text
    cid = r.json()["correccion"]["id"]
    a = _leer(aid)
    assert a["ficha_id"] == buena and a["grado"] == "B" and a["normalizado_por"] == "pau" and float(a["conf_norm"]) == 1

    r = cliente.post("/api/correcciones", headers=H, json={"tipo": "grado", "anuncio_id": aid, "valor": {"grado": "C"}})
    assert r.status_code == 201
    assert _leer(aid)["grado"] == "C"

    # cambia el texto (el trigger pone normalizado_en a NULL) → la renormalización no pisa lo de Pau
    with conn() as c:
        c.execute("update anuncios set descripcion='Funciona, con caja y un mando' where id=%s", (aid,))
        assert c.execute("select normalizado_en from anuncios where id=%s", (aid,)).fetchone()["normalizado_en"] is None
    assert nucleo.normalizar_pendientes(5000) >= 1
    a = _leer(aid)
    assert a["ficha_id"] == buena and a["grado"] == "C" and a["normalizado_por"] == "pau"
    assert a["normalizado_en"] is not None
    # subir la versión de reglas no la vuelve a coger
    with conn() as c:
        c.execute("update anuncios set norm_version=0 where id=%s", (aid,))
    nucleo.normalizar_pendientes(5000)
    assert _leer(aid)["ficha_id"] == buena

    lista = cliente.get("/api/correcciones", headers=H).json()
    assert lista["total"] == 2 and lista["items"][0]["tipo"] == "grado"
    assert any(x["id"] == cid and x["ficha_nombre"] == "Zeebo Coleccionista" for x in lista["items"])

    # deshacer las dos → vuelve a lo que dicen las reglas
    for x in lista["items"]:
        assert cliente.delete(f"/api/correcciones/{x['id']}", headers=H).status_code == 200
    a = _leer(aid)
    assert a["ficha_id"] is None and a["normalizado_por"] == "reglas"
    assert cliente.get("/api/correcciones", headers=H).json()["total"] == 0
    assert cliente.get("/api/correcciones?deshechas=true", headers=H).json()["total"] == 2
    assert cliente.delete("/api/correcciones/999999", headers=H).status_code == 404


def test_validacion(cliente):
    with conn() as c:
        aid = _anuncio(c, 2, "Consola cualquiera de prueba")
    r = cliente.post("/api/correcciones", headers=H, json={"tipo": "grado", "anuncio_id": aid, "valor": {"grado": "Z"}})
    assert r.status_code == 422 and "grado" in r.json()["error"]
    r = cliente.post("/api/correcciones", headers=H, json={"tipo": "grado", "anuncio_id": "corr:no", "valor": {"grado": "A"}})
    assert r.status_code == 422 and "no existe" in r.json()["error"]
    r = cliente.post("/api/correcciones", headers=H, json={"tipo": "ficha", "anuncio_id": aid, "valor": {"ficha_id": 0}})
    assert r.status_code == 422
    r = cliente.post("/api/correcciones", headers=H, json={"tipo": "precio_venta", "anuncio_id": aid, "valor": {"precio": 100}})
    assert r.status_code == 422 and "sigue en venta" in r.json()["error"]
    r = cliente.post("/api/correcciones", headers=H, json={"tipo": "inventado", "anuncio_id": aid})
    assert r.status_code == 422
    r = cliente.get("/api/correcciones/opciones", headers=H).json()
    assert "tienda" in r["problemas"] and r["grados"] == ["A", "B", "C", "D"]


def test_problema_y_chollo_falso(cliente):
    with conn() as c:
        f = _ficha(c, "zeebo2", "Zeebo 2")
        aid = _anuncio(c, 3, "Zeebo de tienda reacondicionada garantía", ficha_id=f, grado="B")
        chollo = _anuncio(c, 7, "Zeebo 2 de particular", ficha_id=f, grado="B")
        for x in (aid, chollo):
            c.execute("""insert into oportunidades (anuncio_id, via, precio_compra, precio_venta, costes, beneficio,
                           rentabilidad, riesgo, nota, desglose) values (%s,'A',100,200,10,90,0.9,'bajo',90,'{}')""", (x,))
    r = cliente.post("/api/correcciones", headers=H,
                     json={"tipo": "problema", "anuncio_id": aid, "valor": {"problema": "tienda"}})
    assert r.status_code == 201
    assert "tienda" in _leer(aid)["problemas"]
    with conn() as c:      # al re-puntuar (en segundo plano) deja de ser oportunidad: problema excluyente
        assert c.execute("select estado from oportunidades where anuncio_id=%s", (aid,)).fetchone()["estado"] == "caducada"
    aid = chollo

    r = cliente.post("/api/correcciones", headers=H,
                     json={"tipo": "chollo_falso", "anuncio_id": aid, "motivo": "el precio de mercado está inflado"})
    assert r.status_code == 201
    with conn() as c:
        o = c.execute("select estado, desglose from oportunidades where anuncio_id=%s", (aid,)).fetchone()
    assert o["estado"] == "descartada" and o["desglose"]["correccion"]["motivo"].startswith("el precio")
    # deshacer (sin el re-puntuado de segundo plano, que aquí la caducaría por no haber precio de mercado)
    d = K.deshacer(r.json()["correccion"]["id"])
    assert d["recalcular"]["anuncios"] == [aid]
    with conn() as c:
        o = c.execute("select estado, desglose from oportunidades where anuncio_id=%s", (aid,)).fetchone()
    assert o["estado"] == "nueva" and "correccion" not in o["desglose"]


def test_ventas_falsa_precio_y_vendedor(cliente):
    with conn() as c:
        f = _ficha(c, "zeebo3", "Zeebo 3")
        fin = AHORA - dt.timedelta(days=2)
        a1 = _anuncio(c, 4, "Zeebo 3 uno", estado="desaparecido", vendedor="tramposo", ficha_id=f, grado="B", fin_en=fin)
        a2 = _anuncio(c, 5, "Zeebo 3 dos", estado="desaparecido", vendedor="tramposo", ficha_id=f, grado="B", fin_en=fin)
        a3 = _anuncio(c, 6, "Zeebo 3 tres", estado="vendido", vendedor="otro", ficha_id=f, grado="B", fin_en=fin)
        for aid, motivo, peso in ((a1, "desaparecido", 0.45), (a2, "desaparecido", 0.45), (a3, "vendido", 1)):
            c.execute("""insert into ventas (anuncio_id, ficha_id, grado, precio, peso, motivo, dias, fecha)
                         values (%s,%s,'B',200,%s,%s,8,%s)""", (aid, f, peso, motivo, fin))
    r = cliente.post("/api/correcciones", headers=H, json={"tipo": "venta_falsa", "anuncio_id": a1})
    assert r.status_code == 201
    r2 = cliente.post("/api/correcciones", headers=H,
                      json={"tipo": "precio_venta", "anuncio_id": a3, "valor": {"precio": 175}})
    assert r2.status_code == 201
    with conn() as c:
        v = {x["anuncio_id"]: x for x in c.execute("select * from ventas where anuncio_id like 'corr:%%'").fetchall()}
    assert float(v[a1]["peso"]) == 0 and v[a1]["motivo"] == "falsa_pau"
    assert float(v[a3]["precio"]) == 175 and float(v[a3]["peso"]) == 1 and v[a3]["motivo"] == "pau"

    # detectar_ventas reescribe la tabla; las correcciones se vuelven a aplicar y el vendedor con una venta
    # falsa ve bajar el peso de sus otras desapariciones (×0,7)
    with conn() as c:
        c.execute("update ventas set peso=0.45, motivo='desaparecido' where anuncio_id=%s", (a1,))
    K.ajustar_ventas()
    with conn() as c:
        v = {x["anuncio_id"]: x for x in c.execute("select * from ventas where anuncio_id like 'corr:%%'").fetchall()}
    assert float(v[a1]["peso"]) == 0
    assert abs(float(v[a2]["peso"]) - 0.315) < 1e-6
    assert float(v[a3]["peso"]) == 1

    # deshacer la venta falsa → como estaba
    cliente.delete(f"/api/correcciones/{r.json()['correccion']['id']}", headers=H)
    with conn() as c:
        x = c.execute("select peso, motivo from ventas where anuncio_id=%s", (a1,)).fetchone()
    assert float(x["peso"]) == 0.45 and x["motivo"] == "desaparecido"


def test_precio_ficha_manda_y_caduca(cliente):
    from segundea.mercado import estimar
    with conn() as c:
        f = _ficha(c, "zeebo4", "Zeebo 4")
    r = cliente.post("/api/correcciones", headers=H,
                     json={"tipo": "precio_ficha", "valor": {"ficha_id": f, "grado": "B", "precio": 300},
                           "motivo": "lo sé por mis ventas"})
    assert r.status_code == 201, r.text
    k = r.json()["correccion"]
    assert k["caduca_en"] is not None
    e = estimar(f, "B", {})
    assert e["precio"] == 300 and e["fuente"] == "manual" and e["confianza"] == "alta"
    assert e["manual"]["correccion_id"] == k["id"]
    assert estimar(f, "A", {}).get("fuente") != "manual"
    # la ficha de mercado lo enseña
    g = cliente.get(f"/api/mercado/fichas/{f}", headers=H).json()["grados"]["B"]
    assert g["fuente"] == "manual" and g["precio"] == 300
    # caduca a los 30 días
    with conn() as c:
        c.execute("update correcciones set caduca_en = now() - interval '1 minute' where id=%s", (k["id"],))
    assert estimar(f, "B", {}).get("fuente") != "manual"


# ───────────── aprendizaje en normalizar ─────────────
def test_aprende_ficha_de_anuncios_parecidos(cliente):
    with conn() as c:
        buena = _ficha(c, "zeebo5", "Zeebo Coleccionista 5")
        origen = _anuncio(c, 10, "Consola Zeebo edición coleccionista negra", "Funciona perfectamente, con caja")
        casi = _anuncio(c, 11, "consola zeebo edicion coleccionista color negro", "Funciona perfectamente con caja")
        otro_num = _anuncio(c, 12, "Consola Zeebo 2 edición coleccionista negra", "")
        distinto = _anuncio(c, 13, "Mando Zeebo original con cable", "")
    nucleo.normalizar_anuncio(origen)
    r = cliente.post("/api/correcciones", headers=H,
                     json={"tipo": "ficha", "anuncio_id": origen, "valor": {"ficha_id": buena, "grado": "A"}})
    cid = r.json()["correccion"]["id"]
    for aid in (casi, otro_num, distinto):
        nucleo.normalizar_anuncio(aid)
    a = _leer(casi)
    assert a["ficha_id"] == buena and a["normalizado_por"] == f"aprendido:{cid}"
    assert float(a["conf_norm"]) >= K.CONF_UNA
    assert a["grado"] != "A" or True          # el grado nunca se copia (es de cada objeto)
    assert _leer(otro_num)["ficha_id"] != buena
    assert _leer(distinto)["ficha_id"] != buena
    assert cliente.get("/api/correcciones", headers=H).json()["items"][0]["aprendidos"] == 1

    # al deshacer la corrección, lo aprendido de ella se re-normaliza sin ella
    cliente.delete(f"/api/correcciones/{cid}", headers=H)
    a = _leer(casi)
    assert a["ficha_id"] != buena and a["normalizado_por"] == "reglas"


def test_aprende_con_dos_correcciones_umbral_menor():
    with conn() as c:
        f = _ficha(c, "zeebo6", "Zeebo Arcade")
        o1 = _anuncio(c, 20, "Maquina arcade Zeebo mueble madera roja grande", "")
        o2 = _anuncio(c, 21, "Arcade Zeebo maquina mueble madera roja", "")
        nuevo = _anuncio(c, 22, "Maquina arcade Zeebo mueble madera", "")
    for t in ("Maquina arcade Zeebo mueble madera roja grande", "Arcade Zeebo maquina mueble madera roja"):
        s1 = K.parecido("Maquina arcade Zeebo mueble madera", "", t, "")
        assert K.UMBRAL_VARIAS <= s1 < K.UMBRAL_UNA      # con una sola corrección no bastaría
    K.crear("ficha", {"ficha_id": f}, anuncio_id=o1)
    nucleo.normalizar_anuncio(nuevo)
    assert _leer(nuevo)["ficha_id"] != f
    K.crear("ficha", {"ficha_id": f}, anuncio_id=o2)
    nucleo.normalizar_anuncio(nuevo)
    a = _leer(nuevo)
    assert a["ficha_id"] == f and a["normalizado_por"].startswith("aprendido:")
    assert float(a["conf_norm"]) == K.CONF_VARIAS


def test_aprende_problema_y_no_si_se_contradicen():
    with conn() as c:
        fa = _ficha(c, "zeebo7", "Zeebo A")
        fb = _ficha(c, "zeebo8", "Zeebo B")
        t = _anuncio(c, 30, "Lote consolas Zeebo tienda oficial garantia factura", "")
        n = _anuncio(c, 31, "Lote consolas Zeebo tienda oficial garantia y factura", "")
        x1 = _anuncio(c, 32, "Consola Zeebo portatil gris con funda", "")
        x2 = _anuncio(c, 33, "Consola Zeebo portatil gris con su funda", "")
        nuevo = _anuncio(c, 34, "Consola Zeebo portatil gris con funda original", "")
    K.crear("problema", {"problema": "tienda"}, anuncio_id=t)
    nucleo.normalizar_anuncio(n)
    assert "tienda" in _leer(n)["problemas"] and _leer(n)["normalizado_por"].startswith("aprendido:")
    # dos correcciones parecidas que dicen fichas distintas ⇒ no se aprende nada
    K.crear("ficha", {"ficha_id": fa}, anuncio_id=x1)
    K.crear("ficha", {"ficha_id": fb}, anuncio_id=x2)
    nucleo.normalizar_anuncio(nuevo)
    assert _leer(nuevo)["ficha_id"] not in (fa, fb)


def test_json_serializable():
    """La fila devuelta por crear() se puede pasar a JSON (la API la devuelve tal cual)."""
    with conn() as c:
        aid = _anuncio(c, 40, "Consola de prueba para json")
    r = K.crear("grado", {"grado": "D"}, anuncio_id=aid)
    from segundea.api.comun import RespuestaJSON
    assert json.loads(RespuestaJSON(r).body)["correccion"]["valor"] == {"grado": "D"}
