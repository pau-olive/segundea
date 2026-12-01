"""Tiempo en venderse por análisis de supervivencia (13/11).

Problema que resuelve: el radar lleva pocos días siguiendo anuncios, así que la mediana de días de las ventas
detectadas solo ve las ventas RÁPIDAS (las lentas aún no han terminado) ⇒ sale optimista (sesgo de censura).

Cada anuncio seguido es una observación de su «edad» (días desde que se publicó en Wallapop):
  entrada  = edad cuando lo vimos por primera vez (`primera_vez − publicado_en`): truncamiento por la izquierda,
             solo está «en riesgo» desde que lo seguimos (uno que vemos con 40 días no dice nada de los días 0–40)
  salida   = edad al terminar (`fin_en`) o la última vez que lo vimos vivo (`ultima_vez`) si sigue activo
  evento   = venta con su peso (tabla `ventas`: vendido 1, reservado y desaparece 0,9 … desaparecido poco);
             la parte (1 − peso) cuenta como censurada en ese momento. Activos, retirados sin venta,
             republicados sin hijo… = censurados. Reservados que siguen ahí: medio evento al reservarse.
  republicados: el anuncio nuevo hereda la edad del original (es el mismo objeto sin vender) y el viejo no cuenta.

Modelo: log-normal AFT  log T = a_grupo + b·x + s·Z,  x = log(precio / mediana de lo que se pide en su ficha+grado)
(más caro ⇒ tarda más). b y s por nicho (máxima verosimilitud con truncamiento y censura); el intercepto a con
respaldo jerárquico nicho → familia (marca+modelo; en Lego el tema) → ficha → ficha+grado: cada nivel es un
estimador penalizado con previa N(a_padre, TAU²), así con pocos datos se queda cerca del padre.

Honestidad: el modelo solo se cree dentro del `horizonte` (edad hasta la que hay ≥ MIN_RIESGO anuncios en
riesgo, sin huecos, en algún nivel de su cadena: la forma sale de ahí). Si la mediana prevista cae más allá ⇒ no se da un número sino un límite inferior
(«más de X días», `limite_inferior=True`). `eventos` (suma de pesos de venta) dice cuánto fiarse.

API:
    modelo_de(ficha_id, grado) -> dict | None        parámetros listos para prever() (cache en memoria 30 min)
    prever(params, precio) -> dict                    {"dias", "mediana", "mas_de", "limite_inferior", "prob_14d",
                                                       "intervalo_dias", "intervalo_p14", "eventos", "nivel", ...}
    tiempo_venta(ficha_id, grado, precio) -> dict | None
    observaciones(c, corte=None) / ajustar(obs)       para el backtest
Sin numpy (como estadistica.py).
"""
from __future__ import annotations

import logging
import math
import threading
import time
from datetime import datetime

log = logging.getLogger("segundea.mercado.tiempos")

TAU = 0.5                 # sd (en log-días) de cada nivel respecto a su padre
MIN_RIESGO = 5.0          # anuncios (ponderados) en riesgo para fiarse del modelo a esa edad
MIN_EVENTOS_NIVEL = 3.0   # eventos para que un nivel cuente como «el que manda» (informativo)
MIN_EVENTOS_FIABLE = 10.0 # por debajo: provisional
PESO_RESERVADO = 0.5      # reservado y aún publicado: medio evento al reservarse
X_MAX = 0.7               # |log(precio relativo)| máximo (≈ ×2); más allá se trata como 0,7
X_FUERA = math.log(2.5)   # precio < 40 % o > 250 % de la mediana: absurdo/otro producto, fuera
EDAD_MIN = 0.01           # días (un anuncio no puede salir antes de entrar)
CACHE_SEG = 1800
Z90 = 1.6449              # intervalo del 90 %

# previas débiles del ajuste por nicho (log-días): a ~ N(ln 10, 3²) · b ~ N(2, 2²) · log s ~ N(ln 1,5, 1²)
PREVIA = {"a": (math.log(10), 3.0), "b": (2.0, 2.0), "ls": (math.log(1.5), 1.0)}

_SQ2 = math.sqrt(2.0)
_LSQ2PI = 0.5 * math.log(2 * math.pi)


# ───────────── normal ─────────────
def _log_sup(z: float) -> float:
    """log P(Z > z) estable."""
    if z < 30:
        v = 0.5 * math.erfc(z / _SQ2)
        if v > 0:
            return math.log(v)
    return -z * z / 2 - _LSQ2PI - math.log(z) + math.log1p(-1 / (z * z))


def _mills(z: float) -> float:
    """φ(z) / P(Z > z) (riesgo de la normal)."""
    return math.exp(-z * z / 2 - _LSQ2PI - _log_sup(z))


def _Phi(z: float) -> float:
    return 0.5 * math.erfc(-z / _SQ2)


# ───────────── observaciones ─────────────
# obs = (entrada, t_evento, peso_evento, t_censura, x) en días de edad; peso_evento 0 ⇒ solo censura
def _pseudos(obs):
    """Cada observación se parte en evento (peso w) y censura (peso 1−w): para Kaplan-Meier y riesgo."""
    for t0, te, w, tc, _x in obs:
        if w > 0:
            yield t0, te, w, True
        if w < 1:
            yield t0, tc, 1 - w, False


def km(obs) -> list[tuple[float, float, float]]:
    """Kaplan-Meier ponderado con truncamiento por la izquierda: [(t, S(t), en_riesgo)] en cada evento."""
    ps = list(_pseudos(obs))
    tiempos = sorted({t for _, t, _, ev in ps if ev})
    s, out = 1.0, []
    for t in tiempos:
        n = sum(w for t0, t1, w, _ in ps if t0 < t <= t1)
        d = sum(w for _, t1, w, ev in ps if ev and t1 == t)
        if n > 0:
            s *= max(0.0, 1 - d / n)
        out.append((t, s, n))
    return out


def km_en(curva, t: float) -> float:
    s = 1.0
    for ti, si, _ in curva:
        if ti > t:
            break
        s = si
    return s


def en_riesgo(obs, t: float) -> float:
    return sum(w for t0, t1, w, _ in _pseudos(obs) if t0 < t <= t1)


def horizonte(obs, minimo: float = MIN_RIESGO, paso: float = 0.25, tope: float = 180.0) -> float:
    """Edad hasta la que hay siempre ≥ `minimo` anuncios en riesgo (desde el primer paso, sin huecos)."""
    ps = [(t0, t1, w) for t0, t1, w, _ in _pseudos(obs)]
    if not ps:
        return 0.0
    # barrido: cambios de riesgo en entradas (+w) y salidas (−w)
    marcas = sorted([(t0, w) for t0, _, w in ps] + [(t1, -w) for _, t1, w in ps])
    t, h, i, n = paso, 0.0, 0, 0.0
    while t <= tope:
        while i < len(marcas) and marcas[i][0] < t:
            n += marcas[i][1]
            i += 1
        # quien sale exactamente en t sigue en riesgo en t (t0 < t <= t1): ya restado si t1 < t
        if n + 1e-9 < minimo:
            break
        h = t
        t += paso
    return h


# ───────────── log-normal con truncamiento y censura ─────────────
def _loglik_grad(obs, a: float, b: float, ls: float, con_b: bool = True):
    """(log-verosimilitud, [d/da, d/db, d/dls])."""
    s = math.exp(ls)
    ll = ga = gb = gs = 0.0
    for t0, te, w, tc, x in obs:
        mu = a + b * x
        g_mu = g_s = 0.0
        if w > 0:
            z = (math.log(te) - mu) / s
            ll += w * (-z * z / 2 - ls - math.log(te) - _LSQ2PI)
            g_mu += w * z / s
            g_s += w * (z * z - 1) / s
        if w < 1:
            z = (math.log(tc) - mu) / s
            ll += (1 - w) * _log_sup(z)
            h = _mills(z)
            g_mu += (1 - w) * h / s
            g_s += (1 - w) * h * z / s
        if t0 > EDAD_MIN:
            z = (math.log(t0) - mu) / s
            ll -= _log_sup(z)
            h = _mills(z)
            g_mu -= h / s
            g_s -= h * z / s
        ga += g_mu
        gb += g_mu * x
        gs += g_s * s
    return ll, [ga, gb if con_b else 0.0, gs]


def _previa(th):
    v = g = 0.0
    out = []
    for k, x in zip(("a", "b", "ls"), th):
        m, sd = PREVIA[k]
        v -= (x - m) ** 2 / (2 * sd * sd)
        out.append(-(x - m) / (sd * sd))
    return v, out


def _resolver3(H, g):
    """Resuelve H·d = g (3×3) por Gauss con pivote."""
    M = [list(H[i]) + [g[i]] for i in range(3)]
    for c in range(3):
        p = max(range(c, 3), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        if abs(M[c][c]) < 1e-12:
            return None
        for r in range(3):
            if r != c:
                f = M[r][c] / M[c][c]
                M[r] = [M[r][k] - f * M[c][k] for k in range(4)]
    return [M[i][3] / M[i][i] for i in range(3)]


def ajustar_nicho(obs, iters: int = 40) -> dict:
    """Máxima verosimilitud penalizada de (a, b, log s) para todo un nicho."""
    th = [PREVIA["a"][0], PREVIA["b"][0], PREVIA["ls"][0]]

    def f(t):
        ll, g = _loglik_grad(obs, *t)
        pv, pg = _previa(t)
        return ll + pv, [g[i] + pg[i] for i in range(3)]

    val, g = f(th)
    for _ in range(iters):
        eps = 1e-4
        H = []
        for j in range(3):
            tp = list(th)
            tm = list(th)
            tp[j] += eps
            tm[j] -= eps
            gp, gm = f(tp)[1], f(tm)[1]
            H.append([(gp[i] - gm[i]) / (2 * eps) for i in range(3)])
        H = [[(H[i][j] + H[j][i]) / 2 for j in range(3)] for i in range(3)]
        d = _resolver3([[-x for x in fila] for fila in H], g)
        if d is None or sum(x * y for x, y in zip(d, g)) <= 0:
            d = [0.05 * x for x in g]                     # Hessiana rara: paso de gradiente
        paso, mejor = 1.0, None
        while paso > 1e-4:
            nt = [th[i] + paso * max(-2.0, min(2.0, d[i])) for i in range(3)]
            nv, ng = f(nt)
            if nv >= val - 1e-9:
                mejor = (nt, nv, ng)
                break
            paso /= 2
        if mejor is None:
            break
        mejora = mejor[1] - val
        th, val, g = mejor
        if mejora < 1e-7:
            break
    return {"a": th[0], "b": th[1], "s": math.exp(th[2])}


def ajustar_intercepto(obs, b: float, s: float, a0: float, tau: float = TAU, iters: int = 30) -> tuple[float, float]:
    """a del grupo con previa N(a0, tau²), b y s fijos. Devuelve (a, error típico posterior)."""
    ls = math.log(s)

    def g(a):
        return (_loglik_grad(obs, a, b, ls, con_b=False)[1][0] if obs else 0.0) - (a - a0) / (tau * tau)

    a = a0
    h2 = -1 / (tau * tau)
    for _ in range(iters):
        ga = g(a)
        h2 = (g(a + 1e-4) - g(a - 1e-4)) / 2e-4
        if h2 >= 0:
            h2 = -1 / (tau * tau)
        paso = max(-1.5, min(1.5, -ga / h2))
        a += paso
        if abs(paso) < 1e-6:
            break
    return a, 1 / math.sqrt(-h2)


# ───────────── carga ─────────────
SQL_OBS = """
select a.id, a.ficha_id, a.grado, coalesce(a.nicho, f.nicho) as nicho, a.precio, a.estado, a.publicado_en,
       a.primera_vez, a.ultima_vez, a.fin_en, a.republicado_de, f.marca, f.modelo, f.atributos->>'tema' as tema,
       v.peso, v.fecha as v_fecha,
       (select min(h.en) from historial h where h.anuncio_id = a.id and h.tipo = 'reservado') as reservado_en
from anuncios a
join fichas f on f.id = a.ficha_id
left join ventas v on v.anuncio_id = a.id
where a.estado <> 'descartado' and a.grado is not null and a.problemas = '[]'::jsonb
  and (%(corte)s::timestamptz is null or a.primera_vez < %(corte)s::timestamptz)
"""


def familia_de(nicho: str | None, marca: str | None, modelo: str | None, tema: str | None) -> str:
    if nicho == "lego":
        return f"lego|tema:{(tema or '?').lower()}"
    return f"{nicho}|{marca or ''}|{modelo or ''}"


def _dias(desde: datetime, hasta: datetime) -> float:
    return (hasta - desde).total_seconds() / 86400


def observaciones(c, corte: datetime | None = None) -> list[dict]:
    """Una observación por objeto seguido (cadenas de republicados unidas). Con `corte`, lo que se sabía entonces."""
    return obs_de_filas(c.execute(SQL_OBS, {"corte": corte}).fetchall(), corte)


def obs_de_filas(filas: list[dict], corte: datetime | None = None) -> list[dict]:
    """Igual que observaciones() a partir de las filas de SQL_OBS (para el backtest con un volcado)."""
    if corte is not None:
        filas = [f for f in filas if f["primera_vez"] < corte]
    por_id = {f["id"]: f for f in filas}
    con_hijo = {f["republicado_de"] for f in filas if f["republicado_de"]}
    out = []
    for f in filas:
        if f["id"] in con_hijo and f["estado"] == "republicado":
            continue                                   # su historia sigue en el anuncio nuevo
        raiz, vistos = f, set()
        while raiz["republicado_de"] and raiz["republicado_de"] in por_id and raiz["id"] not in vistos:
            vistos.add(raiz["id"])
            raiz = por_id[raiz["republicado_de"]]
        base = raiz["publicado_en"] or raiz["primera_vez"]
        entrada = max(0.0, _dias(base, raiz["primera_vez"]))
        fin = f["fin_en"] if f["estado"] not in ("activo", "reservado") else None
        vivo_hasta = f["ultima_vez"] or f["primera_vez"]
        peso, t_ev = 0.0, None
        if fin is not None and (corte is None or fin <= corte):
            if f["peso"]:
                peso, t_ev = float(f["peso"]), f["v_fecha"] or fin
                # terminó entre la última vez que se vio vivo y cuando se notó: punto medio (si el radar estuvo
                # parado días, fin_en es tardío y alargaría la duración)
                vivo = f["ultima_vez"]
                if vivo and vivo < t_ev:
                    t_ev = vivo + (t_ev - vivo) / 2
            salida = fin
        else:
            salida = vivo_hasta if fin is None else fin
            if corte is not None:
                salida = min(salida, corte)
            r = f["reservado_en"]
            if f["estado"] == "reservado" and r and (corte is None or r <= corte):
                peso, t_ev = PESO_RESERVADO, r
        if corte is not None and t_ev is not None and t_ev > corte:
            peso, t_ev = 0.0, None
        t_c = max(_dias(base, salida), entrada + EDAD_MIN)
        t_e = max(_dias(base, t_ev), entrada + EDAD_MIN) if t_ev is not None else t_c
        out.append({"id": f["id"], "ficha_id": f["ficha_id"], "grado": f["grado"], "nicho": f["nicho"],
                    "familia": familia_de(f["nicho"], f["marca"], f["modelo"], f["tema"]),
                    "precio": float(f["precio"]), "entrada": max(entrada, 0.0), "t_evento": t_e,
                    "peso": peso, "t_censura": t_c})
    return out


def _mediana(v: list[float]) -> float | None:
    if not v:
        return None
    v = sorted(v)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def precios_ref(obs: list[dict]) -> dict:
    """Mediana de lo que se pide por (ficha, grado) y por ficha (respaldo)."""
    por_g, por_f = {}, {}
    for o in obs:
        por_g.setdefault((o["ficha_id"], o["grado"]), []).append(o["precio"])
        por_f.setdefault(o["ficha_id"], []).append(o["precio"])
    ref = {k: _mediana(v) for k, v in por_f.items()}
    ref.update({k: _mediana(v) for k, v in por_g.items() if len(v) >= 5})
    return ref


def _ref_de(ref: dict, ficha_id, grado):
    return ref.get((ficha_id, grado)) or ref.get(ficha_id)


def x_de(precio: float, referencia: float | None) -> float | None:
    if not referencia or not precio or precio <= 0:
        return 0.0
    x = math.log(precio / referencia)
    if abs(x) > X_FUERA:
        return None
    return max(-X_MAX, min(X_MAX, x))


def ajustar(obs: list[dict]) -> dict:
    """Modelo completo: por nicho (a, b, s) y por grupo (a, se, eventos, horizonte)."""
    ref = precios_ref(obs)
    tuplas = {}
    for o in obs:
        x = x_de(o["precio"], _ref_de(ref, o["ficha_id"], o["grado"]))
        if x is None:
            continue
        t = (o["entrada"], o["t_evento"], o["peso"], o["t_censura"], x)
        for clave in (("n", o["nicho"]), ("fam", o["familia"]), ("f", o["ficha_id"]),
                      ("fg", o["ficha_id"], o["grado"])):
            tuplas.setdefault(clave, []).append(t)
    padre = {}
    for o in obs:
        padre[("fam", o["familia"])] = ("n", o["nicho"])
        padre[("f", o["ficha_id"])] = ("fam", o["familia"])
        padre[("fg", o["ficha_id"], o["grado"])] = ("f", o["ficha_id"])
    grupos, nichos = {}, {}
    for clave in sorted(tuplas, key=lambda k: ("n", "fam", "f", "fg").index(k[0])):
        ob = tuplas[clave]
        info = {"n": len(ob), "eventos": round(sum(t[2] for t in ob), 2), "horizonte": horizonte(ob)}
        if clave[0] == "n":
            p = ajustar_nicho(ob)
            nichos[clave[1]] = p
            a, se = ajustar_intercepto(ob, p["b"], p["s"], p["a"], tau=3.0)
            info.update(a=a, se=se, b=p["b"], s=p["s"])
        else:
            pa = grupos.get(padre[clave])
            if pa is None:
                continue
            a, se = ajustar_intercepto(ob, pa["b"], pa["s"], pa["a"])
            info.update(a=a, se=math.sqrt(se * se), b=pa["b"], s=pa["s"], padre=padre[clave])
        grupos[clave] = info
    return {"nichos": nichos, "grupos": grupos, "ref": ref, "padre": padre}


def parametros(modelo: dict, ficha_id: int, grado: str | None) -> dict | None:
    """Parámetros para prever() del grupo más concreto que exista (ficha+grado → ficha → familia → nicho)."""
    g, pa = modelo["grupos"], modelo["padre"]
    clave = ("fg", ficha_id, grado)
    if clave not in g:
        clave = ("f", ficha_id)
    if clave not in g:
        return None
    cadena = [clave]
    while cadena[-1] in pa:
        cadena.append(pa[cadena[-1]])
    # nivel que manda (informativo + horizonte): el más concreto con eventos suficientes
    nivel = next((k for k in cadena if k in g and g[k]["eventos"] >= MIN_EVENTOS_NIVEL), cadena[-1])
    nombres = {"fg": "ficha_grado", "f": "ficha", "fam": "familia", "n": "nicho"}
    info, inl = g[clave], g.get(nivel, g[clave])
    return {"a": round(info["a"], 4), "se": round(info["se"], 4), "b": round(info["b"], 4), "s": round(info["s"], 4),
            "ref_precio": _ref_de(modelo["ref"], ficha_id, grado),
            "eventos": info["eventos"], "n": info["n"], "nivel": nombres[nivel[0]],
            "eventos_nivel": inl["eventos"],
            # la forma (b, s) y el respaldo salen de toda la cadena: el modelo vale hasta donde llegue cualquiera
            "horizonte": max(g[k]["horizonte"] for k in cadena if k in g)}


def prever(p: dict, precio: float | None, dias: float = 14.0) -> dict:
    """Mediana de días, prob. de vender en `dias` e intervalos (90 %) al `precio`. Si la mediana cae fuera del
    horizonte observado, `mediana` = None y `mas_de` = horizonte (límite inferior honesto)."""
    x = x_de(float(precio or 0), p.get("ref_precio"))
    x = X_MAX if x is None else x          # precio fuera de rango: lo prudente (tarda)
    mu, s, se = p["a"] + p["b"] * x, p["s"], p["se"]
    med = math.exp(mu)
    lo, hi = math.exp(mu - Z90 * se), math.exp(mu + Z90 * se)
    lt = math.log(dias)
    p14 = _Phi((lt - mu) / s)
    p14_lo, p14_hi = _Phi((lt - mu - Z90 * se) / s), _Phi((lt - mu + Z90 * se) / s)
    hz = float(p.get("horizonte") or 0)
    limite = med > hz
    eventos = float(p.get("eventos_nivel") or 0)
    out = {"mediana": None if limite else round(med, 1), "mas_de": round(math.floor(hz * 2) / 2, 1) if limite else None,
           "limite_inferior": limite, "mediana_modelo": round(med, 1), "prob_14d": round(p14, 3), "intervalo_dias": [round(lo, 1), round(hi, 1)],
           "intervalo_p14": [round(p14_lo, 3), round(p14_hi, 3)], "eventos": p.get("eventos"),
           "eventos_nivel": eventos, "nivel": p.get("nivel"), "horizonte": hz,
           "precio_relativo": round(math.exp(x), 3), "metodo": "supervivencia",
           "provisional": limite or eventos < MIN_EVENTOS_FIABLE}
    out["dias"] = out["mas_de"] if limite else out["mediana"]
    return out


# ───────────── cache ─────────────
_cache: dict = {"t": 0.0, "modelo": None}
_cerrojo = threading.Lock()


def limpiar_cache() -> None:
    _cache.update(t=0.0, modelo=None)


def modelo_actual() -> dict | None:
    with _cerrojo:
        if _cache["modelo"] is not None and time.monotonic() - _cache["t"] < CACHE_SEG:
            return _cache["modelo"]
        from ..db import conn
        t = time.monotonic()
        try:
            with conn() as c:
                obs = observaciones(c)
            m = ajustar(obs)
        except Exception as e:  # noqa: BLE001 — sin modelo se usa el método antiguo, no se tumba nada
            log.warning("tiempos: no se pudo ajustar: %s", e)
            m = None
        _cache.update(t=time.monotonic(), modelo=m)
        if m:
            log.info("tiempos: %d observaciones, %d grupos en %.1f s", len(obs), len(m["grupos"]),
                     time.monotonic() - t)
        return m


def modelo_de(ficha_id: int, grado: str | None) -> dict | None:
    m = modelo_actual()
    return parametros(m, ficha_id, grado) if m else None


def tiempo_venta(ficha_id: int, grado: str | None, precio: float) -> dict | None:
    p = modelo_de(ficha_id, grado)
    return prever(p, precio) if p else None
