"""Pruebas de segundea.mercado.tiempos (tiempo en venderse por análisis de supervivencia).
Las puras no tocan la base; las de `observaciones` crean fichas 'prueba|…' y anuncios 'prueba:…' y los borran."""
import itertools
import json
import math
import random
from datetime import datetime, timedelta, timezone

import pytest

from segundea.mercado import tiempos as T

AHORA = datetime.now(timezone.utc)
_cont = itertools.count(1)


# ───────────── puras ─────────────
def test_km_sin_truncamiento_es_el_clasico():
    # 4 anuncios: ventas a los 1 y 3 días, censurados a los 2 y 4
    obs = [(0, 1, 1, 1, 0), (0, 2, 0, 2, 0), (0, 3, 1, 3, 0), (0, 4, 0, 4, 0)]
    k = T.km(obs)
    assert T.km_en(k, 1) == pytest.approx(0.75)
    assert T.km_en(k, 3) == pytest.approx(0.75 * 0.5)


def test_truncamiento_por_la_izquierda_no_cuenta_antes_de_entrar():
    # uno visto por primera vez con 40 días no está en riesgo el día 1
    obs = [(0, 1, 1, 1, 0), (0, 2, 0, 2, 0), (40, 41, 0, 41, 0)]
    assert T.en_riesgo(obs, 1) == 2
    assert T.km_en(T.km(obs), 1) == pytest.approx(0.5)
    assert T.en_riesgo(obs, 40.5) == 1


def test_evento_con_peso_parte_en_evento_y_censura():
    obs = [(0, 1, 0.2, 1, 0), (0, 5, 0, 5, 0)]
    assert T.km_en(T.km(obs), 1) == pytest.approx(1 - 0.2 / 2)


def _simular(n, mu, s, b=2.0, dias_seguidos=3.0, semilla=1):
    """Mercado log-normal: anuncios publicados en los últimos 60 días; el radar empieza a mirar hoy−3 d y ve los
    que siguen vivos (los viejos con truncamiento) y los nuevos. Devuelve tuplas de observación."""
    rnd = random.Random(semilla)
    obs = []
    while len(obs) < n:
        x = rnd.uniform(-0.3, 0.3)
        t = math.exp(mu + b * x + s * rnd.gauss(0, 1))
        pub = -rnd.uniform(0, 60)                          # publicado (día, 0 = inicio del radar − …)
        inicio_radar = -dias_seguidos
        entrada = max(0.0, inicio_radar - pub)
        if pub + t <= inicio_radar:
            continue                                       # vendido antes de que llegara el radar: no se ve
        salida_obs = 0 - pub                               # edad hoy
        if t <= salida_obs:
            obs.append((max(entrada, 0.0), max(t, entrada + 0.01), 1.0, max(t, entrada + 0.01), x))
        else:
            obs.append((entrada, salida_obs, 0.0, max(salida_obs, entrada + 0.01), x))
    return obs


def test_ajuste_corrige_el_sesgo_de_censura():
    """Con 3 días de radar la mediana de las ventas vistas sale muy optimista; el modelo se acerca a la real."""
    mu, s = math.log(12), 1.0
    obs = _simular(3000, mu, s)
    vistas = sorted(t for t0, t, w, _, _ in obs if w > 0)
    ingenua = vistas[len(vistas) // 2] - 0          # mediana de EDAD al vender de lo visto
    p = T.ajustar_nicho(obs)
    assert abs(math.log(math.exp(p["a"]) / 12)) < 0.35          # mediana real 12 d (±40 %)
    assert p["b"] > 0.8                                          # más caro ⇒ tarda más
    assert abs(math.exp(p["a"]) - 12) < abs(ingenua - 12) or ingenua > 12   # ninguna «ventas rápidas» ganan
    # y la estimación sin truncamiento (tratar la entrada como 0) sería distinta: el truncamiento importa
    p0 = T.ajustar_nicho([(0, te, w, tc, x) for _, te, w, tc, x in obs])
    assert abs(p0["a"] - p["a"]) > 0.05


def test_jerarquia_pocos_datos_se_queda_cerca_del_padre():
    obs = _simular(1500, math.log(10), 1.0, semilla=2)
    p = T.ajustar_nicho(obs)
    pocos = [(0, 0.5, 1.0, 0.5, 0.0)]                           # una venta rapidísima
    a, se = T.ajustar_intercepto(pocos, p["b"], p["s"], p["a"])
    assert abs(a - p["a"]) < 0.8 and se > 0.3
    muchos = [(0, 1.0, 1.0, 1.0, 0.0)] * 200
    a2, se2 = T.ajustar_intercepto(muchos, p["b"], p["s"], p["a"])
    assert a2 < a and se2 < se


def _params(**kw):
    p = {"a": math.log(10), "se": 0.2, "b": 2.0, "s": 1.0, "ref_precio": 100.0, "eventos": 30.0,
         "eventos_nivel": 30.0, "n": 100, "nivel": "ficha_grado", "horizonte": 20.0}
    p.update(kw)
    return p


def test_prever_mediana_intervalo_y_precio():
    r = T.prever(_params(), 100)
    assert r["mediana"] == pytest.approx(10, abs=0.1) and r["limite_inferior"] is False and not r["provisional"]
    assert r["intervalo_dias"][0] < 10 < r["intervalo_dias"][1]
    assert r["prob_14d"] == pytest.approx(T._Phi(math.log(1.4)), abs=0.002)
    assert r["intervalo_p14"][0] < r["prob_14d"] < r["intervalo_p14"][1]
    assert T.prever(_params(), 120)["mediana"] > 10 > T.prever(_params(), 85)["mediana"]


def test_prever_limite_inferior_honesto_y_provisional():
    r = T.prever(_params(horizonte=4.3), 100)                   # solo se ha observado hasta 4,3 días
    assert r["mediana"] is None and r["limite_inferior"] and r["mas_de"] == 4.0 and r["dias"] == 4.0
    assert r["provisional"] and r["mediana_modelo"] == pytest.approx(10, abs=0.1)
    assert T.prever(_params(eventos_nivel=3), 100)["provisional"] is True


def test_precio_absurdo_fuera_y_relativo_acotado():
    assert T.x_de(30, 100) is None and T.x_de(300, 100) is None
    assert T.x_de(220, 100) == pytest.approx(T.X_MAX)
    assert T.x_de(100, None) == 0.0


# ───────────── con base de datos ─────────────
@pytest.fixture
def db():
    from segundea.db import conn
    creados = {"fichas": []}
    yield conn, creados
    with conn() as c:
        c.execute("delete from ventas where anuncio_id like 'prueba:t%'")
        c.execute("update anuncios set republicado_de = null where id like 'prueba:t%'")
        c.execute("delete from anuncios where id like 'prueba:t%'")
        c.execute("delete from fichas where clave like 'prueba|tiempos|%'")


def _ficha(conn, nombre="PS5 Prueba"):
    with conn() as c:
        return c.execute("insert into fichas (clave, nicho, marca, modelo, nombre) values (%s,'consolas','sony',%s,%s) "
                         "returning id", (f"prueba|tiempos|{next(_cont)}", "ps-prueba", nombre)).fetchone()["id"]


def _anuncio(conn, fid, *, publicado, primera, estado="activo", fin=None, ultima=None, peso=None,
             republicado_de=None, reservado=None, precio=300, problemas=None):
    aid = f"prueba:t{next(_cont)}"
    h = lambda d: AHORA - timedelta(days=d) if d is not None else None  # noqa: E731
    with conn() as c:
        c.execute("""insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, precio_inicial, estado,
                       publicado_en, primera_vez, ultima_vez, fin_en, ficha_id, grado, problemas, republicado_de)
                     values (%s,'wallapop',%s,'consolas','PRUEBA',%s,%s,%s,%s,%s,%s,%s,%s,'B',%s::jsonb,%s)""",
                  (aid, aid, precio, precio, estado, h(publicado), h(primera), h(ultima if ultima is not None else
                   (fin if fin is not None else 0)), h(fin), fid, json.dumps(problemas or []), republicado_de))
        if peso:
            c.execute("insert into ventas (anuncio_id, ficha_id, grado, precio, peso, motivo, fecha) "
                      "values (%s,%s,'B',%s,%s,'vendido',%s)", (aid, fid, precio, peso, h(fin)))
        if reservado is not None:
            c.execute("insert into historial (anuncio_id, en, tipo) values (%s,%s,'reservado')", (aid, h(reservado)))
    return aid


def test_observaciones_truncamiento_eventos_republicados(db):
    conn, _ = db
    fid = _ficha(conn)
    viejo = _anuncio(conn, fid, publicado=40, primera=2)                                   # activo, visto con 38 d
    vendido = _anuncio(conn, fid, publicado=3, primera=3, estado="vendido", fin=1, ultima=1, peso=1.0)
    reserv = _anuncio(conn, fid, publicado=2, primera=2, estado="reservado", reservado=1)
    padre = _anuncio(conn, fid, publicado=20, primera=5, estado="republicado", fin=3, ultima=3)
    hijo = _anuncio(conn, fid, publicado=3, primera=3, republicado_de=padre)
    roto = _anuncio(conn, fid, publicado=3, primera=3, problemas=["pantalla_rota"])
    with conn() as c:
        obs = {o["id"]: o for o in T.observaciones(c) if o["ficha_id"] == fid}
    assert roto not in obs and padre not in obs                     # roto fuera; el republicado sigue en el hijo
    assert obs[viejo]["entrada"] == pytest.approx(38, abs=0.01) and obs[viejo]["peso"] == 0
    assert obs[viejo]["t_censura"] == pytest.approx(40, abs=0.01)
    assert obs[vendido]["peso"] == 1.0 and obs[vendido]["t_evento"] == pytest.approx(2, abs=0.01)
    assert obs[reserv]["peso"] == T.PESO_RESERVADO and obs[reserv]["t_evento"] == pytest.approx(1, abs=0.01)
    assert obs[hijo]["entrada"] == pytest.approx(15, abs=0.01)       # edad del objeto original (20 − 5)
    assert obs[hijo]["t_censura"] == pytest.approx(20, abs=0.01)
    # con corte hace 1,5 días: la venta (hace 1 d) aún no se sabía ⇒ censurado al corte
    with conn() as c:
        corte = {o["id"]: o for o in T.observaciones(c, AHORA - timedelta(days=1.5)) if o["ficha_id"] == fid}
    assert corte[vendido]["peso"] == 0 and corte[vendido]["t_censura"] == pytest.approx(1.5, abs=0.01)


def test_modelo_de_y_tiempo_venta(db):
    conn, _ = db
    fid = _ficha(conn)
    for i in range(12):
        _anuncio(conn, fid, publicado=3, primera=3, estado="vendido", fin=3 - 0.2 * (i + 1), ultima=3 - 0.2 * (i + 1),
                 peso=1.0, precio=280 + i)
    for i in range(30):
        _anuncio(conn, fid, publicado=3, primera=3, precio=300 + i)
    T.limpiar_cache()
    try:
        p = T.modelo_de(fid, "B")
        assert p and p["eventos"] == pytest.approx(12) and p["nivel"] == "ficha_grado"
        r = T.tiempo_venta(fid, "B", 300)
        assert r["metodo"] == "supervivencia" and 0 < r["prob_14d"] < 1
        assert (r["mediana"] is not None) or (r["limite_inferior"] and r["mas_de"] is not None)
    finally:
        T.limpiar_cache()
