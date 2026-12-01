"""Pruebas de la cola de tareas (segundea.tareas) contra la base de pruebas (DATABASE_URL).
Los módulos radar/normalizar/mercado/oportunidades se sustituyen por stubs locales."""
import json
import sys
import threading
import time
import types

import pytest

from segundea import tareas
from segundea.db import conn, poner_ajuste, ajuste

CLAVE_FICHA = "test|tareas|ps5-digital"


# ───────── utilidades ─────────

def _sql(q, args=()):
    with conn() as c:
        cur = c.execute(q, args)
        return cur.fetchall() if cur.description else None


def _tarea(tid):
    return _sql("select * from tareas where id=%s", (tid,))[0]


@pytest.fixture(autouse=True)
def limpia():
    _sql("delete from tareas")
    _sql("delete from busquedas where nicho='consolas' and keywords like 'ps5 digital%%' and cada_seg=600")
    limite = ajuste("limite_botones_hora")
    ia = ajuste("ia_activa")
    poner_ajuste("limite_botones_hora", 20)
    yield
    _sql("delete from tareas")
    poner_ajuste("limite_botones_hora", limite)
    poner_ajuste("ia_activa", ia)


@pytest.fixture
def ficha_id():
    _sql("""insert into fichas (clave, nicho, marca, modelo, variante, nombre)
            values (%s,'consolas','sony','ps5','digital','PS5 Digital') on conflict (clave) do nothing""",
         (CLAVE_FICHA,))
    return _sql("select id from fichas where clave=%s", (CLAVE_FICHA,))[0]["id"]


@pytest.fixture
def stubs(monkeypatch, ficha_id):
    """Módulos falsos con las firmas del contrato. `llamadas` guarda (función, args, progreso en ese momento)."""
    llamadas = []
    estado = {"n_comparables": 22, "buscar_error": None, "buscar_espera": 0}

    def progreso_actual():
        r = _sql("select progreso from tareas where estado='en_curso' order by id desc limit 1")
        return r[0]["progreso"] if r else None

    def apunta(nombre, *a, **k):
        llamadas.append((nombre, a, k, progreso_actual()))

    radar = types.ModuleType("segundea.radar")

    def buscar(keywords, nicho=None, paginas=1, busqueda_id=None):
        apunta("buscar", keywords, nicho, paginas=paginas, busqueda_id=busqueda_id)
        if estado["buscar_espera"]:
            time.sleep(estado["buscar_espera"])
        if estado["buscar_error"]:
            raise estado["buscar_error"]
        return []

    radar.buscar = buscar
    radar.revisar = lambda ids: (apunta("revisar", list(ids)), {"revisados": len(ids), "cambios": 0})[1]

    normalizar = types.ModuleType("segundea.normalizar")
    normalizar.normalizar_pendientes = lambda limite=500: (apunta("normalizar_pendientes", limite), 0)[1]

    def identificar(texto, nicho=None):
        apunta("identificar", texto, nicho)
        if "ps5" in texto.lower():
            return {"ficha_id": ficha_id, "clave": CLAVE_FICHA, "nombre": "PS5 Digital", "nicho": "consolas",
                    "grado": "B" if "buen estado" in texto.lower() else None,
                    "extras": {"mandos": 2} if "2 mandos" in texto else {}, "problemas": [], "conf": 0.9}
        return {"ficha_id": None, "clave": None, "nombre": None, "nicho": None, "grado": None,
                "extras": {}, "problemas": [], "conf": 0.0}

    normalizar.identificar = identificar

    mercado = types.ModuleType("segundea.mercado")
    mercado.detectar_ventas = lambda: (apunta("detectar_ventas"), 0)[1]
    mercado.recalcular = lambda ficha_id=None: (apunta("recalcular", ficha_id), 1)[1]

    def estimar(fid, grado, extras=None):
        apunta("estimar", fid, grado, extras)
        n = estado["n_comparables"]
        return {"precio": 250, "rango": [230, 270], "rapido": 230, "maximo": 270,
                "confianza": "alta" if n >= 10 else "baja", "n_comparables": n}

    mercado.estimar = estimar

    oportunidades = types.ModuleType("segundea.oportunidades")
    oportunidades.puntuar = lambda aid: (apunta("puntuar", aid), {"nota": 50})[1]
    oportunidades.puntuar_pendientes = lambda: (apunta("puntuar_pendientes"), 3)[1]

    def simular(precio_compra, ficha_id, grado, extras=None, arreglo_id=None, nicho=None):
        b = 250 - precio_compra
        return {"A": {"compra": precio_compra, "beneficio": b, "rentabilidad": b / precio_compra},
                "elegida": "A"}

    oportunidades.simular = simular

    for nombre, m in (("radar", radar), ("normalizar", normalizar), ("mercado", mercado),
                      ("oportunidades", oportunidades)):
        monkeypatch.setitem(sys.modules, f"segundea.{nombre}", m)
    return types.SimpleNamespace(llamadas=llamadas, estado=estado, ficha_id=ficha_id)


def _nombres(stubs):
    return [x[0] for x in stubs.llamadas]


# ───────── crear_tarea: límite y enfriamiento ─────────

def test_limite_por_hora():
    poner_ajuste("limite_botones_hora", 3)
    ids = [tareas.crear_tarea("tasar", {"texto": f"cosa {i}"}) for i in range(3)]
    assert len(set(ids)) == 3
    with pytest.raises(tareas.LimiteSuperado) as e:
        tareas.crear_tarea("tasar", {"texto": "otra cosa"})
    assert 3500 <= e.value.reintentar_en_seg <= 3601
    assert "límite" in str(e.value)
    # la más antigua se creó hace 50 min ⇒ hay hueco en ~10 min
    _sql("update tareas set creada_en = now() - interval '50 minutes' where id=%s", (ids[0],))
    with pytest.raises(tareas.LimiteSuperado) as e:
        tareas.crear_tarea("tasar", {"texto": "otra cosa"})
    assert 590 <= e.value.reintentar_en_seg <= 601
    # pasada la hora, vuelve a dejar
    _sql("update tareas set creada_en = now() - interval '61 minutes' where id=%s", (ids[0],))
    assert tareas.crear_tarea("tasar", {"texto": "otra cosa"}) not in ids
    assert tareas.uso_botones() == {"usados_hora": 3, "limite_hora": 3}


def test_enfriamiento_misma_ficha(ficha_id):
    a = tareas.crear_tarea("actualizar_ficha", {"ficha_id": ficha_id})
    assert tareas.crear_tarea("actualizar_ficha", {"id": ficha_id}) == a          # pendiente
    _sql("update tareas set estado='hecha', creada_en=now()-interval '4 minutes' where id=%s", (a,))
    assert tareas.crear_tarea("actualizar_ficha", {"ficha_id": ficha_id}) == a    # hecha hace 4 min
    _sql("update tareas set creada_en=now()-interval '6 minutes' where id=%s", (a,))
    b = tareas.crear_tarea("actualizar_ficha", {"ficha_id": ficha_id})            # hace 6 min ⇒ nueva
    assert b != a
    _sql("update tareas set estado='error' where id=%s", (b,))
    assert tareas.crear_tarea("actualizar_ficha", {"ficha_id": ficha_id}) not in (a, b)  # si falló, se reintenta


def test_enfriamiento_no_gasta_cupo_y_tasar_compara_texto():
    poner_ajuste("limite_botones_hora", 2)
    a = tareas.crear_tarea("tasar", {"texto": "PS5  Digital con 2 mandos"})
    for _ in range(5):
        assert tareas.crear_tarea("tasar", {"texto": "ps5 digital con 2 mandos "}) == a
    n = tareas.crear_tarea("actualizar_nicho", {"nicho": "consolas"})
    assert tareas.crear_tarea("actualizar_nicho", {"id": "Consolas"}) == n
    with pytest.raises(tareas.LimiteSuperado):
        tareas.crear_tarea("tasar", {"texto": "iphone 13"})


def test_un_nicho_largo_en_curso_no_se_duplica():
    a = tareas.crear_tarea("actualizar_nicho", {"nicho": "lego"})
    _sql("update tareas set estado='en_curso', creada_en=now()-interval '9 minutes' where id=%s", (a,))
    assert tareas.crear_tarea("actualizar_nicho", {"nicho": "lego"}) == a


def test_parametros_malos(ficha_id):
    with pytest.raises(ValueError, match="No existe la ficha"):
        tareas.crear_tarea("actualizar_ficha", {"ficha_id": 99999999})
    with pytest.raises(ValueError, match="nicho"):
        tareas.crear_tarea("actualizar_nicho", {"nicho": "barcos"})
    with pytest.raises(ValueError):
        tareas.crear_tarea("tasar", {"texto": "  "})
    with pytest.raises(ValueError):
        tareas.crear_tarea("borrar_todo", {})


def test_crear_concurrente_respeta_limite_y_enfriamiento():
    poner_ajuste("limite_botones_hora", 5)
    ids, limites, cerrojo = [], [], threading.Lock()

    def pulsa(i):
        try:
            r = tareas.crear_tarea("tasar", {"texto": f"producto {i % 8}"})
            with cerrojo:
                ids.append(r)
        except tareas.LimiteSuperado:
            with cerrojo:
                limites.append(i)

    hilos = [threading.Thread(target=pulsa, args=(i,)) for i in range(24)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert _sql("select count(*) as n from tareas")[0]["n"] == 5
    assert len(set(ids)) == 5 and limites


# ───────── coger_tarea: concurrencia ─────────

def test_dos_trabajadores_no_cogen_la_misma():
    for i in range(30):
        _sql("insert into tareas (tipo, params) values ('recalcular', %s::jsonb)", (json.dumps({"i": i}),))
    cogidas, cerrojo = [], threading.Lock()

    def trabajador():
        while (t := tareas.coger_tarea()) is not None:
            with cerrojo:
                cogidas.append(t["id"])
            time.sleep(0.01)

    hilos = [threading.Thread(target=trabajador) for _ in range(4)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert len(cogidas) == 30 and len(set(cogidas)) == 30
    assert _sql("select count(*) as n from tareas where estado='en_curso'")[0]["n"] == 30


def test_skip_locked_salta_la_bloqueada():
    a = _sql("insert into tareas (tipo) values ('recalcular') returning id")[0]["id"]
    b = _sql("insert into tareas (tipo) values ('recalcular') returning id")[0]["id"]
    # otro trabajador tiene cogida la fila «a» en una transacción abierta
    with conn() as c:
        c.execute("select id from tareas where id=%s for update", (a,))
        t = tareas.coger_tarea()
        assert t["id"] == b
        assert tareas.coger_tarea() is None


def test_coger_solo_rapidas():
    _sql("insert into tareas (tipo) values ('actualizar_nicho')")
    r = _sql("insert into tareas (tipo) values ('tasar') returning id")[0]["id"]
    assert tareas.coger_tarea(tareas.RAPIDAS)["id"] == r
    assert tareas.coger_tarea(tareas.RAPIDAS) is None
    assert tareas.coger_tarea()["tipo"] == "actualizar_nicho"


# ───────── ejecución ─────────

def test_actualizar_ficha(stubs):
    _sql("""insert into anuncios (id, plataforma, item_id, titulo, precio, precio_inicial, ficha_id, estado)
            values ('test:tareas1','test','tareas1','PS5 digital prueba',200,200,%s,'activo')
            on conflict (id) do update set ficha_id=excluded.ficha_id, estado='activo'""", (stubs.ficha_id,))
    try:
        tid = tareas.crear_tarea("actualizar_ficha", {"ficha_id": stubs.ficha_id})
        assert tareas.procesar_pendientes() == 1
        t = _tarea(tid)
        assert t["estado"] == "hecha", t["error"]
        assert t["progreso"] == "Hecho" and t["terminada_en"]
        assert _nombres(stubs)[:6] == ["buscar", "revisar", "normalizar_pendientes", "detectar_ventas",
                                       "recalcular", "puntuar"]
        buscar = stubs.llamadas[0]
        assert buscar[1] == ("PS5 Digital", "consolas") and buscar[2]["paginas"] == 2
        assert buscar[3] == "Buscando «PS5 Digital» en Wallapop…"
        assert stubs.llamadas[4][1] == (stubs.ficha_id,) and stubs.llamadas[4][3] == "Recalculando precio…"
        assert "test:tareas1" in stubs.llamadas[1][1][0]
        r = t["resultado"]
        assert r["revisados"] >= 1 and r["candidatas"] >= 1 and r["duracion_seg"] >= 0
    finally:
        _sql("delete from anuncios where id='test:tareas1'")


def test_actualizar_nicho(stubs):
    tid = tareas.crear_tarea("actualizar_nicho", {"nicho": "lego"})
    tareas.procesar_pendientes()
    t = _tarea(tid)
    assert t["estado"] == "hecha", t["error"]
    n_busq = _sql("select count(*) as n from busquedas where nicho='lego' and activa")[0]["n"]
    buscas = [x for x in stubs.llamadas if x[0] == "buscar"]
    assert len(buscas) == n_busq == t["resultado"]["busquedas"]
    assert all(x[2]["paginas"] == 2 and x[2]["busqueda_id"] for x in buscas)
    assert buscas[0][3].endswith(f"(1/{n_busq})…")
    assert "puntuar_pendientes" in _nombres(stubs) and t["resultado"]["oportunidades"] == 3


def test_recalcular(stubs):
    tid = tareas.crear_tarea("recalcular", {})
    tareas.procesar_pendientes()
    assert _tarea(tid)["estado"] == "hecha"
    assert _nombres(stubs) == ["detectar_ventas", "recalcular", "puntuar_pendientes"]
    assert stubs.llamadas[1][1] == (None,)


def test_error_queda_en_la_tarea_y_la_cola_sigue(stubs):
    stubs.estado["buscar_error"] = RuntimeError("se ha roto el radar")
    mala = tareas.crear_tarea("actualizar_ficha", {"ficha_id": stubs.ficha_id})
    buena = tareas.crear_tarea("recalcular", {})
    assert tareas.procesar_pendientes() == 2
    t = _tarea(mala)
    assert t["estado"] == "error" and "se ha roto el radar" in t["error"] and "RuntimeError" in t["error"]
    assert t["progreso"].startswith("Buscando")
    assert _tarea(buena)["estado"] == "hecha"
    s = _sql("select error from salud where componente='tareas'")
    assert s and "se ha roto el radar" in s[0]["error"]


def test_wallapop_pausado_da_mensaje_claro(stubs):
    from segundea.limitador import Pausado
    stubs.estado["buscar_error"] = Pausado("wallapop pausado 1500 s más")
    tid = tareas.crear_tarea("actualizar_ficha", {"ficha_id": stubs.ficha_id})
    tareas.procesar_pendientes()
    assert "Wallapop" in _tarea(tid)["error"] and "pausa" in _tarea(tid)["error"]


def test_tiempo_maximo_entre_pasos(stubs):
    stubs.estado["buscar_espera"] = 1.5
    tid = tareas.crear_tarea("actualizar_ficha", {"ficha_id": stubs.ficha_id})
    t = tareas.coger_tarea()
    tareas.ejecutar(t, max_seg=1)
    t = _tarea(tid)
    assert t["estado"] == "error" and "Ha tardado más de 1 s" in t["error"] and "Buscando" in t["error"]
    assert "revisar" not in _nombres(stubs)


def _hijo_colgado(tarea_id, max_seg):
    """Proceso hijo que se queda colgado (como una petición que nunca vuelve)."""
    from segundea.db import conn as c2
    with c2() as c:
        c.execute("update tareas set progreso='Buscando en Wallapop…' where id=%s", (tarea_id,))
    time.sleep(120)


def test_tiempo_maximo_mata_el_proceso(monkeypatch):
    monkeypatch.setattr(tareas, "MARGEN_HIJO_SEG", 1)
    tid = tareas.crear_tarea("recalcular", {})
    t = tareas.coger_tarea()
    inicio = time.monotonic()
    # 8 s: con el servidor cargado el hijo tarda en arrancar y escribir su progreso
    tareas.ejecutar_aislado(t, max_seg=8, objetivo=_hijo_colgado)
    assert time.monotonic() - inicio < 30
    t = _tarea(tid)
    assert t["estado"] == "error" and "se ha cortado" in t["error"] and "Buscando en Wallapop" in t["error"]


def test_proceso_hijo_real_cierra_la_tarea():
    """Con el _hijo de verdad (spawn): sin módulo mercado aún, la tarea acaba en error, no colgada."""
    import importlib.util
    if importlib.util.find_spec("segundea.mercado"):
        pytest.skip("el módulo mercado ya existe: esta prueba es para la fase sin él")
    tid = tareas.crear_tarea("recalcular", {})
    tareas.ejecutar_aislado(tareas.coger_tarea(), max_seg=30)
    t = _tarea(tid)
    assert t["estado"] == "error" and "ModuleNotFoundError" in t["error"]


def test_recuperar_colgadas():
    a = _sql("""insert into tareas (tipo, estado, empezada_en) values
                ('tasar','en_curso', now() - interval '20 minutes') returning id""")[0]["id"]
    b = _sql("""insert into tareas (tipo, estado, empezada_en) values
                ('actualizar_nicho','en_curso', now() - interval '20 minutes') returning id""")[0]["id"]
    assert tareas.recuperar_colgadas() == 1
    assert _tarea(a)["estado"] == "error" and _tarea(b)["estado"] == "en_curso"


def test_trabajador_nunca_muere(monkeypatch):
    llamadas = {"n": 0}
    parar = threading.Event()

    def coger(_tipos=None):
        llamadas["n"] += 1
        if llamadas["n"] == 1:
            raise ConnectionError("base caída un momento")
        if llamadas["n"] >= 3:
            parar.set()
        return None

    monkeypatch.setattr(tareas, "coger_tarea", coger)
    monkeypatch.setattr(tareas, "ESPERA_ERROR_SEG", 0.05)
    monkeypatch.setattr(tareas, "ESPERA_VACIA_SEG", 0.05)
    h = threading.Thread(target=tareas._trabajador, args=("t0", None, False, parar, {}))
    h.start()
    h.join(5)
    assert not h.is_alive() and llamadas["n"] >= 3
    assert "base caída" in _sql("select error from salud where componente='tareas'")[0]["error"]


# ───────── tasar ─────────

def test_tasar_con_datos(stubs):
    tid = tareas.crear_tarea("tasar", {"texto": "PS5 digital con 2 mandos, buen estado"})
    tareas.procesar_pendientes()
    t = _tarea(tid)
    assert t["estado"] == "hecha", t["error"]
    r = t["resultado"]
    assert "buscar" not in _nombres(stubs)                  # 22 comparables: no hace falta Wallapop
    assert r["identificar"]["ficha_id"] == stubs.ficha_id and r["identificar"]["grado"] == "B"
    # simular: beneficio = 250 − compra; mínimo 30 € y 20 % ⇒ máximo 208 €
    assert r["precio_maximo"] == 208
    assert r["simulacion"]["A"]["compra"] == 208 and r["recomendado"] is True
    assert r["mercado"]["precio"] == 250 and "208" in r["mensaje"]
    b = _sql("select * from busquedas where id=%s", (r["busqueda_id"],))[0]
    assert b["nicho"] == "consolas" and b["keywords"] == "ps5 digital" and b["activa"]
    # tasar lo mismo otra vez (tras el enfriamiento) no duplica la búsqueda
    _sql("update tareas set creada_en=now()-interval '10 minutes'")
    tid2 = tareas.crear_tarea("tasar", {"texto": "PS5 digital con 2 mandos, buen estado"})
    tareas.procesar_pendientes()
    assert _tarea(tid2)["resultado"]["busqueda_id"] == r["busqueda_id"]


def test_tasar_pocos_datos_busca_y_no_recomienda(stubs):
    stubs.estado["n_comparables"] = 2
    tid = tareas.crear_tarea("tasar", {"texto": "ps5 digital"})
    tareas.procesar_pendientes()
    r = _tarea(tid)["resultado"]
    nombres = _nombres(stubs)
    assert nombres.index("buscar") < nombres.index("normalizar_pendientes") < nombres.index("recalcular")
    assert [x for x in stubs.llamadas if x[0] == "buscar"][0][2]["paginas"] == 2
    assert r["recomendado"] is False and "pocos datos" in r["mensaje"]
    assert any("se supone «B»" in a for a in r["avisos"])


def test_tasar_desconocido(stubs):
    tid = tareas.crear_tarea("tasar", {"texto": "cosa rarísima"})
    tareas.procesar_pendientes()
    t = _tarea(tid)
    assert t["estado"] == "hecha"
    assert t["resultado"]["mercado"] is None and "No he reconocido" in t["resultado"]["mensaje"]
    assert "buscar" in _nombres(stubs) and t["resultado"]["busqueda_id"] is None


import base64 as _b64
JPG = _b64.b64encode(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64).decode()   # cabecera JPEG


def test_tasar_foto_sin_ia(stubs):
    poner_ajuste("ia_activa", False)
    tid = tareas.crear_tarea("tasar", {"texto": "ps5 digital", "foto_base64": "data:image/jpeg;base64," + JPG})
    tareas.procesar_pendientes()
    t = _tarea(tid)
    assert any("IA está desactivada" in a for a in t["resultado"]["avisos"])
    assert "foto_base64" not in t["params"]                 # no se guarda la foto una vez hecha


def test_tasar_foto_con_ia(stubs, monkeypatch):
    """La llamada a Claude se sustituye por un cliente falso (no se gasta nada)."""
    import anthropic
    pedido = {}

    class Falso:
        def __init__(self, **kw):
            self.messages = self

        def create(self, **kw):
            pedido.update(kw)
            texto = json.dumps({"descripcion": "PS5 Digital con 2 mandos y caja", "grado": "C",
                                "problemas_visibles": ["arañazos en la tapa"]})
            return types.SimpleNamespace(stop_reason="end_turn",
                                         content=[types.SimpleNamespace(type="text", text=texto)])

    monkeypatch.setattr(anthropic, "Anthropic", Falso)
    monkeypatch.setattr(tareas.config, "ANTHROPIC_API_KEY", "sk-prueba")
    poner_ajuste("ia_activa", True)
    tid = tareas.crear_tarea("tasar", {"texto": "", "foto_base64": JPG})
    tareas.procesar_pendientes()
    t = _tarea(tid)
    assert t["estado"] == "hecha", t["error"]
    r = t["resultado"]
    assert r["foto"]["grado"] == "C" and r["identificar"]["ficha_id"] == stubs.ficha_id
    assert r["identificar"]["grado"] == "C" and "arañazos en la tapa" in r["identificar"]["problemas"]
    img = pedido["messages"][0]["content"][0]
    assert img["source"]["media_type"] == "image/jpeg" and pedido["model"] == tareas.config.MODELO_LECTOR
    assert pedido["output_config"]["format"]["type"] == "json_schema"


def test_tasar_foto_ia_rechaza(stubs, monkeypatch):
    import anthropic

    class Falso:
        def __init__(self, **kw):
            self.messages = self

        def create(self, **kw):
            return types.SimpleNamespace(stop_reason="refusal", content=[])

    monkeypatch.setattr(anthropic, "Anthropic", Falso)
    monkeypatch.setattr(tareas.config, "ANTHROPIC_API_KEY", "sk-prueba")
    poner_ajuste("ia_activa", True)
    tid = tareas.crear_tarea("tasar", {"texto": "ps5 digital", "foto_base64": JPG})
    tareas.procesar_pendientes()
    r = _tarea(tid)["resultado"]
    assert any("no ha querido" in a for a in r["avisos"]) and r["identificar"]["ficha_id"] == stubs.ficha_id


def test_tasar_foto_mala(stubs, monkeypatch):
    monkeypatch.setattr(tareas.config, "ANTHROPIC_API_KEY", "sk-prueba")
    poner_ajuste("ia_activa", True)
    tid = tareas.crear_tarea("tasar", {"texto": "ps5 digital", "foto_base64": "esto-no-es-base64!"})
    tareas.procesar_pendientes()
    r = _tarea(tid)["resultado"]
    assert any("Foto no usada" in a for a in r["avisos"]) and r["precio_maximo"] == 208
