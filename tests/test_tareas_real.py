"""Prueba REAL y corta de «Tasar» y «Actualizar ahora» contra Wallapop, en la base de pruebas.

Solo corre con SEGUNDEA_PRUEBA_REAL=1 (hace ~4 peticiones reales, pasando por el limitador).
Mientras radar y normalizar no estén en el repo, aquí hay versiones PROVISIONALES mínimas (solo para
esta prueba): buscar() de verdad contra la API de Wallapop y una normalización por reglas que solo
sabe reconocer la PS5 Digital. Mercado y oportunidades: los de verdad si se pasan en SEGUNDEA_OTROS
(carpeta con un segundea/mercado y segundea/oportunidades), si no, stubs sencillos.
"""
import json
import os
import re
import sys
import types
from datetime import datetime, timezone

import pytest

import segundea
from segundea import tareas
from segundea.db import conn

pytestmark = pytest.mark.skipif(os.environ.get("SEGUNDEA_PRUEBA_REAL") != "1",
                                reason="prueba real contra Wallapop: SEGUNDEA_PRUEBA_REAL=1")

H = {"X-DeviceOS": "0", "Accept": "application/json",
     "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
     "Origin": "https://es.wallapop.com", "Referer": "https://es.wallapop.com/"}
CLAVE = "consolas|sony|ps5|digital"
ACCESORIO = re.compile(r"\b(mando|soporte|funda|juego|cable|cargador|base|skin|pegatina|caja vac[ií]a|"
                       r"auricular|volante|disco|lector|carcasa|dualsense|vinilo)", re.I)


def _ts(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc) if ms else None


# ── radar PROVISIONAL (solo para esta prueba) ──
def _buscar(keywords, nicho=None, paginas=1, busqueda_id=None):
    import httpx
    from segundea.limitador import esperar_turno, frenar
    ids, params = [], {"keywords": keywords, "latitude": 41.3874, "longitude": 2.1686,
                       "order_by": "newest", "source": "search_box"}
    with httpx.Client(headers=H, timeout=20) as h:
        for _ in range(paginas):
            esperar_turno("wallapop")
            r = h.get("https://api.wallapop.com/api/v3/search", params=params)
            if r.status_code in (403, 429):
                frenar("wallapop", 30, f"HTTP {r.status_code} en prueba de tareas")
                raise RuntimeError(f"Wallapop HTTP {r.status_code}")
            r.raise_for_status()
            d = r.json()
            with conn() as c:
                for it in d["data"]["section"]["payload"]["items"]:
                    loc = it.get("location") or {}
                    aid = "wallapop:" + it["id"]
                    c.execute("""insert into anuncios (id, plataforma, item_id, nicho, busqueda_id, titulo, descripcion,
                                   precio, precio_inicial, vendedor_id, ciudad, envio, imagenes, url, publicado_en, estado, raw)
                                 values (%s,'wallapop',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s::jsonb)
                                 on conflict (id) do update set precio=excluded.precio, ultima_vez=now()""",
                              (aid, it["id"], nicho, busqueda_id, it["title"], it.get("description"),
                               it["price"]["amount"], it["price"]["amount"], it.get("user_id"), loc.get("city"),
                               (it.get("shipping") or {}).get("user_allows_shipping"),
                               json.dumps([i["urls"]["medium"] for i in it.get("images", [])]),
                               "https://es.wallapop.com/item/" + it.get("web_slug", it["id"]),
                               _ts(it.get("created_at")),
                               "reservado" if (it.get("reserved") or {}).get("flag") else "activo", json.dumps(it)))
                    ids.append(aid)
            nxt = (d.get("meta") or {}).get("next_page")
            if not nxt:
                break
            params = {"next_page": nxt}
    return ids


# ── normalizar PROVISIONAL: solo reconoce «PS5 Digital» ──
def _ficha_ps5():
    with conn() as c:
        c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre)
                     values (%s,'consolas','sony','ps5','digital','PS5 Digital') on conflict (clave) do nothing""",
                  (CLAVE,))
        return c.execute("select id from fichas where clave=%s", (CLAVE,)).fetchone()["id"]


def _es_ps5_digital(t):
    """Consola PS5 Digital; «Mando PS5…» es accesorio, «PS5 digital con 2 mandos» no."""
    t = t.lower()
    m = re.search(r"ps5|playstation ?5", t)
    acc = ACCESORIO.search(t)
    return bool(m and "digital" in t and not (acc and acc.start() < m.start()))


def _identificar(texto, nicho=None):
    if _es_ps5_digital(texto):
        return {"ficha_id": _ficha_ps5(), "clave": CLAVE, "nombre": "PS5 Digital", "nicho": "consolas",
                "grado": None, "extras": {}, "problemas": [], "conf": 0.8}
    return {"ficha_id": None, "clave": None, "nombre": None, "nicho": nicho, "grado": None,
            "extras": {}, "problemas": [], "conf": 0.0}


def _normalizar_pendientes(limite=500):
    fid = _ficha_ps5()
    with conn() as c:
        filas = c.execute("""select id, titulo from anuncios where normalizado_en is null
                             and titulo ~* 'ps5|playstation ?5' limit %s""", (limite,)).fetchall()
        for f in filas:
            ok = _es_ps5_digital(f["titulo"])
            c.execute("""update anuncios set ficha_id=%s, grado=%s, normalizado_en=now(), normalizado_por='reglas',
                         conf_norm=%s where id=%s""", (fid if ok else None, "B" if ok else None, 0.6 if ok else 0.1, f["id"]))
    return len(filas)


@pytest.fixture
def entorno(monkeypatch):
    radar = types.ModuleType("segundea.radar")
    radar.buscar = _buscar
    radar.revisar = lambda ids: {"revisados": 0, "cambios": 0, "provisional": True}
    normalizar = types.ModuleType("segundea.normalizar")
    normalizar.identificar = _identificar
    normalizar.normalizar_pendientes = _normalizar_pendientes
    monkeypatch.setitem(sys.modules, "segundea.radar", radar)
    monkeypatch.setitem(sys.modules, "segundea.normalizar", normalizar)
    otros = os.environ.get("SEGUNDEA_OTROS")
    if otros:
        monkeypatch.setattr(segundea, "__path__", list(segundea.__path__) + [os.path.join(otros, "segundea")])
    with conn() as c:
        c.execute("delete from tareas")
    yield
    with conn() as c:
        c.execute("delete from tareas")


def _muestra(tid):
    with conn() as c:
        t = c.execute("select * from tareas where id=%s", (tid,)).fetchone()
    print(f"\n── tarea {tid} {t['tipo']} → {t['estado']} ({t['progreso']}) error={t['error']}")
    print(json.dumps(t["resultado"], ensure_ascii=False, indent=1, default=str)[:3500])
    return t


def test_real_tasar_y_actualizar(entorno):
    tid = tareas.crear_tarea("tasar", {"texto": "ps5 digital con 2 mandos"})
    tareas.procesar_pendientes()
    t = _muestra(tid)
    assert t["estado"] == "hecha", t["error"]
    r = t["resultado"]
    assert r["identificar"]["ficha_id"] and r["busqueda_id"]

    fid = r["identificar"]["ficha_id"]
    tid = tareas.crear_tarea("actualizar_ficha", {"ficha_id": fid})
    tareas.procesar_pendientes()
    t = _muestra(tid)
    assert t["estado"] == "hecha", t["error"]
    assert t["resultado"]["encontrados"] > 0
    assert t["resultado"]["duracion_seg"] < 120
