"""Coherencia entre fichas y grados, y respaldo de las fichas con pocos datos (auditoría 12/11).

Problemas que se vieron con los precios de anuncios en venta (sin ventas reales todavía):
  - PS5 Digital 415 € > PS5 con lector 380 €; Xbox Series X Digital 510 € (n=2) > Series X 440 €;
  - fichas con 1–2 anuncios dando cifras absurdas (Galaxy S26 Ultra 1 TB con un p75 de 66.330 €,
    Steam Deck OLED 2 TB 860 € con un solo anuncio).

Reglas (todo PRUDENTE: solo se baja un precio, nunca se sube):
  1. Respaldo (n < `MIN_FIABLE`): si hay una ficha hermana fiable (misma familia, capacidad ≤ la suya) del mismo
     grado, se quitan los comparables fuera de [0,4×, 2,5×] de la hermana y el precio pasa a
     min(propio, mezcla(propio, hermana) con peso n/5). Sin hermana, se queda el suyo. Siempre confianza «baja».
  2. Orden entre fichas (`pares_orden`): digital ≤ con lector, menos capacidad ≤ más capacidad, modelo inferior ≤
     superior, generación anterior ≤ siguiente. Si no se cumple, se baja la inferior al precio de la superior
     (salvo que la superior tenga pocos datos y la inferior no: entonces no se toca y se apunta).
  3. Grados dentro de la ficha: A ≥ B ≥ C ≥ D (se baja el inferior).
Cada cambio queda en `ajustes.correcciones` y en `ajustes.escala` (factor sobre la muestra, para `estimar(excluir)`).
"""
from __future__ import annotations

import re

from .estadistica import cuantil, media, mediana

CAMPOS_PRECIO = ("mediana", "media", "p25", "p40", "p75", "rapido", "maximo")
MIN_FIABLE = 5                 # comparables para que una ficha sirva de referencia (contrato: < 5 ⇒ confianza baja)
RANGO_RESPALDO = (0.4, 2.5)    # comparables de una ficha con pocos datos fuera de esto respecto a la hermana: fuera
ORDEN_GRADOS = ("A", "B", "C", "D")

# Variantes de consola de menos a más valor (misma generación). (clave inferior, clave superior)
ORDEN_CONSOLAS = [
    ("consolas|sony|ps5|digital", "consolas|sony|ps5|estandar"),
    ("consolas|sony|ps5|slim-digital", "consolas|sony|ps5|slim"),
    ("consolas|sony|ps5|estandar", "consolas|sony|ps5|pro"),
    ("consolas|sony|ps5|slim", "consolas|sony|ps5|pro"),
    ("consolas|sony|ps4|normal", "consolas|sony|ps4|pro"),
    ("consolas|sony|ps4|slim", "consolas|sony|ps4|pro"),
    ("consolas|microsoft|xbox-series-x|digital", "consolas|microsoft|xbox-series-x|estandar"),
    ("consolas|microsoft|xbox-series-s|1tb", "consolas|microsoft|xbox-series-x|digital"),
    ("consolas|microsoft|xbox-series-s|1tb", "consolas|microsoft|xbox-series-x|estandar"),
    ("consolas|nintendo|switch|lite", "consolas|nintendo|switch|v2"),
    # Switch sin versión dicha (normalizar ≥ 5): nunca por encima de ninguna de las dos
    ("consolas|nintendo|switch|generica", "consolas|nintendo|switch|v1"),
    ("consolas|nintendo|switch|generica", "consolas|nintendo|switch|v2"),
    ("consolas|nintendo|switch|lite", "consolas|nintendo|switch|generica"),
    ("consolas|nintendo|switch|v2", "consolas|nintendo|switch|oled"),
    ("consolas|nintendo|switch|oled", "consolas|nintendo|switch-2|estandar"),
    ("consolas|nintendo|3ds|normal", "consolas|nintendo|3ds|xl"),
    ("consolas|nintendo|3ds|new", "consolas|nintendo|3ds|new-xl"),
    ("consolas|nintendo|3ds|xl", "consolas|nintendo|3ds|new-xl"),
    ("consolas|nintendo|2ds|normal", "consolas|nintendo|3ds|normal"),
    ("consolas|valve|steam-deck|lcd", "consolas|valve|steam-deck|oled"),
]
# Gama de móviles de menos a más (misma generación y capacidad)
_GAMAS = {
    "iphone": (r"iphone-(\d+)(e)?(?:-(mini|plus|pro-max|pro))?$", ["e", "mini", "", "plus", "pro", "pro-max"]),
    "galaxy": (r"galaxy-s(\d+)()(?:-(fe|plus|ultra))?$", ["fe", "", "plus", "ultra"]),
    "pixel": (r"pixel-(\d+)(a)?(?:-(pro-xl|pro|xl))?$", ["a", "", "pro", "pro-xl"]),
}


def capacidad_gb(variante: str | None) -> int | None:
    """'128gb' → 128, '1tb' → 1024, 'oled-512gb' → 512; None si la variante no lleva capacidad."""
    m = re.search(r"(?:^|-)(\d+)(gb|tb)$", variante or "")
    if not m:
        return None
    return int(m.group(1)) * (1024 if m.group(2) == "tb" else 1)


def grupo_capacidad(f: dict) -> tuple | None:
    """Familia cuyas fichas solo se distinguen por la capacidad (iPhone 15 Pro 128/256/512…, Steam Deck OLED …)."""
    v = f.get("variante")
    if f.get("nicho") == "moviles":
        return (f["nicho"], f.get("marca"), f.get("modelo"))
    if f.get("modelo") == "steam-deck":
        return (f["nicho"], f.get("marca"), f.get("modelo"), (v or "").split("-")[0])
    if f.get("modelo") == "xbox-series-s":
        return (f["nicho"], f.get("marca"), f.get("modelo"))
    return None


def _gama(f: dict):
    """(familia, generación, posición en la gama) de un móvil, o None."""
    if f.get("nicho") != "moviles":
        return None
    for fam, (pat, orden) in _GAMAS.items():
        m = re.match(pat, f.get("modelo") or "")
        if m:
            sub = m.group(2) or m.group(3) or ""         # 'e' (iPhone 16e) / 'a' (Pixel 9a) o el sufijo de gama
            if sub not in orden:
                return None
            return fam, int(m.group(1)), orden.index(sub), orden
    return None


def pares_orden(fichas: dict[int, dict]) -> list[tuple[int, int, str]]:
    """[(ficha inferior, ficha superior, motivo)] que deben cumplir precio(inferior) ≤ precio(superior)."""
    por_clave = {f["clave"]: fid for fid, f in fichas.items() if f.get("clave")}
    pares: list[tuple[int, int, str]] = []
    for a, b in ORDEN_CONSOLAS:
        if a in por_clave and b in por_clave:
            pares.append((por_clave[a], por_clave[b], "variante"))
    grupos: dict = {}
    for fid, f in fichas.items():
        g = grupo_capacidad(f)
        cap = capacidad_gb(f.get("variante"))
        if g is not None and cap is not None:
            grupos.setdefault(g, []).append((cap, fid))
    for miembros in grupos.values():
        for ca, fa in miembros:
            for cb, fb in miembros:
                if ca < cb:
                    pares.append((fa, fb, "capacidad"))
    # Steam Deck LCD ≤ OLED con la misma capacidad
    for fid, f in fichas.items():
        if f.get("modelo") == "steam-deck" and (f.get("variante") or "").startswith("lcd-"):
            oled = f"consolas|valve|steam-deck|oled-{f['variante'][4:]}"
            if oled in por_clave:
                pares.append((fid, por_clave[oled], "variante"))
    # móviles: gama y generación (misma capacidad)
    gamas: dict = {}
    for fid, f in fichas.items():
        g = _gama(f)
        if g:
            gamas[(g[0], g[1], g[2], f.get("variante"))] = fid
    for (fam, gen, pos, var), fid in gamas.items():
        orden = _GAMAS[fam][1]
        for p2 in range(pos + 1, len(orden)):           # siguiente modelo de la gama que exista
            sup = gamas.get((fam, gen, p2, var))
            if sup:
                pares.append((fid, sup, "gama"))
                break
        sig = gamas.get((fam, gen + 1, pos, var))
        if sig:
            pares.append((fid, sig, "generacion"))
    return pares


# ───────────── operaciones sobre filas ─────────────
# fila = dict con los campos de `precios` (precios en float sin redondear), "curva" lista, "ajustes" dict.

def escalar(fila: dict, k: float, motivo: str, **detalle) -> None:
    """Multiplica todos los precios de la fila por k (< 1: solo se baja) y lo apunta."""
    if k >= 0.999:
        return
    for c in CAMPOS_PRECIO:
        if fila.get(c) is not None:
            fila[c] = fila[c] * k
    for pt in fila.get("curva") or []:
        if pt.get("precio") is not None:
            pt["precio"] = pt["precio"] * k
    aj = fila["ajustes"]
    aj["escala"] = round(float(aj.get("escala") or 1.0) * k, 4)
    aj.setdefault("correcciones", []).append({"motivo": motivo, "factor": round(k, 4), **detalle})


def _restats(fila: dict, muestra: list) -> None:
    """Recalcula mediana/media/cuantiles con la muestra reducida; rápido/máximo/curva en proporción."""
    pares = [(float(m[1]), float(m[2])) for m in muestra]
    viejo = fila["mediana"]
    nuevo = {"mediana": mediana(pares), "media": media(pares), "p25": cuantil(pares, 0.25),
             "p40": cuantil(pares, 0.40), "p75": cuantil(pares, 0.75)}
    z = fila["ajustes"].get("z_mediana_ventas")
    if z and fila.get("fuente") in ("ventas", "ventas_ajustadas"):
        from .precios import mediana_prudente     # aquí dentro: precios importa este módulo
        mediana_prudente(nuevo, pares, float(z))
    k = nuevo["mediana"] / viejo if viejo else 1.0
    fila.update(nuevo)
    if fila.get("rapido") is not None:
        fila["rapido"] = min(fila["rapido"] * k, nuevo["mediana"])
    if fila.get("maximo") is not None:
        # el máximo viejo podía venir del p75 del atípico (66.330 €): se rehace con los límites de precios.py
        fila["maximo"] = max(min(fila["maximo"] * k, nuevo["mediana"] * 1.45), nuevo["p75"] or 0)
    for pt in fila.get("curva") or []:
        pt["precio"] = pt["precio"] * k
    quitados = {m[0] for m in fila["ajustes"].get("muestra") or []} - {m[0] for m in muestra}
    fila["ajustes"]["muestra"] = muestra
    fila["n_comparables"] = max(len(muestra), int(fila["n_comparables"] or 0) - len(quitados))
    fila["comparables"] = [c for c in fila.get("comparables") or [] if c not in quitados]


def _n(fila: dict) -> int:
    return int(fila.get("n_comparables") or 0)


def respaldo(filas: dict, fichas: dict[int, dict]) -> None:
    """Fichas con menos de MIN_FIABLE comparables: confianza baja y, si hay hermana fiable, precio prudente."""
    hermanas: dict = {}
    for fid, f in fichas.items():
        g = grupo_capacidad(f)
        if g is not None:
            hermanas.setdefault(g, []).append(fid)
    for (fid, gr), fila in filas.items():
        n = _n(fila)
        if n >= MIN_FIABLE or fila.get("mediana") is None:
            continue
        aj = fila["ajustes"]
        aj["pocos_datos"] = True
        fila["confianza"] = "baja"
        f = fichas.get(fid) or {}
        g = grupo_capacidad(f)
        if g is None:
            continue
        cap = capacidad_gb(f.get("variante"))
        cands = []
        for h in hermanas.get(g, []):
            fh = filas.get((h, gr))
            if h == fid or fh is None or _n(fh) < MIN_FIABLE or fh.get("mediana") is None:
                continue
            ch = capacidad_gb(fichas[h].get("variante"))
            if cap is None or ch is None:
                # capacidad desconocida: la referencia prudente es la capacidad más baja conocida
                if cap is None and ch is not None:
                    cands.append((-ch, h, fh))
                continue
            if ch <= cap:
                cands.append((ch, h, fh))            # la de capacidad más cercana por debajo (o igual)
        if not cands:
            continue
        _, h, fh = max(cands, key=lambda x: x[0])
        ref = float(fh["mediana"])
        muestra = aj.get("muestra") or []
        dentro = [m for m in muestra if RANGO_RESPALDO[0] * ref <= float(m[1]) <= RANGO_RESPALDO[1] * ref]
        fuera = len(muestra) - len(dentro)
        if dentro and fuera:
            _restats(fila, dentro)
            n = _n(fila)
        elif not dentro and muestra:
            # nada creíble: el precio es el de la hermana
            escalar(fila, ref / fila["mediana"], "respaldo_sin_datos_creibles", ficha=fichas[h].get("clave"))
            aj["respaldo"] = {"ficha": fichas[h].get("clave"), "precio": round(ref, 2), "fuera_de_rango": fuera}
            continue
        propio = float(fila["mediana"])
        w = min(1.0, n / MIN_FIABLE)
        final = min(propio, w * propio + (1 - w) * ref)
        aj["respaldo"] = {"ficha": fichas[h].get("clave"), "precio": round(ref, 2), "propio": round(propio, 2),
                          "n_propio": n, "fuera_de_rango": fuera}
        if propio > 0:
            escalar(fila, final / propio, "respaldo", ficha=fichas[h].get("clave"))


def orden_fichas(filas: dict, fichas: dict[int, dict], pares: list[tuple[int, int, str]]) -> bool:
    """Una pasada de «inferior ≤ superior». Devuelve True si cambió algo."""
    cambio = False
    grados = {g for _, g in filas}
    for inf, sup, motivo in pares:
        for gr in grados:
            fi, fs = filas.get((inf, gr)), filas.get((sup, gr))
            if not fi or not fs or fi.get("mediana") is None or fs.get("mediana") is None:
                continue
            if fi["mediana"] <= fs["mediana"] * 1.0001:
                continue
            if _n(fs) < MIN_FIABLE <= _n(fi):
                pend = fi["ajustes"].setdefault("incoherencias", [])
                if fichas[sup]["clave"] not in pend:
                    pend.append(fichas[sup]["clave"])          # la superior tiene pocos datos: no arrastra
                continue
            escalar(fi, fs["mediana"] / fi["mediana"], f"orden:{motivo}", tope=fichas[sup].get("clave"))
            cambio = True
    return cambio


def orden_grados(filas: dict) -> bool:
    cambio = False
    fids = {fid for fid, _ in filas}
    for fid in fids:
        for alto, bajo in zip(ORDEN_GRADOS, ORDEN_GRADOS[1:]):
            fa, fb = filas.get((fid, alto)), filas.get((fid, bajo))
            if not fa or not fb or fa.get("mediana") is None or fb.get("mediana") is None:
                continue
            if fb["mediana"] > fa["mediana"] * 1.0001:
                if _n(fa) < MIN_FIABLE <= _n(fb):
                    continue                    # el grado alto tiene pocos datos: no arrastra al que sí tiene
                escalar(fb, fa["mediana"] / fb["mediana"], "orden:grado", tope=alto)
                cambio = True
    return cambio


def ajustar(filas: dict, fichas: dict[int, dict]) -> None:
    """Respaldo + coherencia entre fichas y grados, en el sitio. `filas` = {(ficha_id, grado): fila}."""
    respaldo(filas, fichas)
    pares = pares_orden(fichas)
    for _ in range(20):                 # solo baja precios ⇒ converge
        a = orden_fichas(filas, fichas, pares)
        b = orden_grados(filas)
        if not (a or b):
            break
