"""Estadística pura (sin base de datos): cuantiles ponderados, atípicos, curva precio → días.

Todo trabaja con listas de (valor, peso). Nada de numpy para que se pueda probar en cualquier sitio.
"""
from __future__ import annotations

import math


def cuantil(pares: list[tuple[float, float]], q: float) -> float | None:
    """Cuantil ponderado con interpolación (q en 0..1). `pares` = [(valor, peso)]."""
    pares = sorted((v, w) for v, w in pares if w > 0)
    if not pares:
        return None
    if len(pares) == 1:
        return float(pares[0][0])
    total = sum(w for _, w in pares)
    # posición de cada punto = centro de su masa acumulada (como el método "hazen" ponderado)
    acum, pos = 0.0, []
    for v, w in pares:
        pos.append(((acum + w / 2) / total, v))
        acum += w
    if q <= pos[0][0]:
        return float(pos[0][1])
    if q >= pos[-1][0]:
        return float(pos[-1][1])
    for (p0, v0), (p1, v1) in zip(pos, pos[1:]):
        if p0 <= q <= p1:
            t = 0 if p1 == p0 else (q - p0) / (p1 - p0)
            return float(v0 + t * (v1 - v0))
    return float(pos[-1][1])


def mediana(pares):
    return cuantil(pares, 0.5)


def media(pares) -> float | None:
    total = sum(w for _, w in pares if w > 0)
    if total <= 0:
        return None
    return sum(v * w for v, w in pares if w > 0) / total


def quitar_atipicos(items: list, valor=lambda x: x[0], peso=lambda x: x[1], z_max: float = 3.0) -> list:
    """Quita atípicos en escala logarítmica: z modificado con MAD; si la MAD es 0, cae a IQR (1,5×).
    Con menos de 4 puntos no quita nada (no hay base para decidir)."""
    vals = [(math.log(max(valor(i), 0.01)), peso(i), i) for i in items if valor(i) and valor(i) > 0]
    if len(vals) < 4:
        return [i for _, _, i in vals]
    pares = [(lv, w) for lv, w, _ in vals]
    med = mediana(pares)
    mad = mediana([(abs(lv - med), w) for lv, w in pares])
    if mad and mad > 1e-6:
        escala = 1.4826 * mad
        # suelo: nunca considerar atípico algo a menos de ±25 % de la mediana
        return [i for lv, _, i in vals if abs(lv - med) <= max(z_max * escala, math.log(1.25))]
    q1, q3 = cuantil(pares, 0.25), cuantil(pares, 0.75)
    iqr = (q3 - q1) if q1 is not None and q3 is not None else 0
    margen = max(1.5 * iqr, math.log(1.25))
    return [i for lv, _, i in vals if q1 - margen <= lv <= q3 + margen]


def phi(x: float) -> float:
    """Normal estándar acumulada."""
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def ajustar_elasticidad(puntos: list[tuple[float, float, float]], defecto: float,
                        minimo_puntos: int = 8) -> tuple[float, float, str]:
    """Ajuste ponderado de log(días) = a + b·log(precio/mediana).
    `puntos` = [(ratio_precio, dias, peso)]. Devuelve (b, sigma, fuente).
    Con pocos datos o pendiente absurda, devuelve el valor por defecto."""
    pts = [(math.log(r), math.log(max(d, 0.5)), w) for r, d, w in puntos if r > 0 and d is not None and w > 0]
    if len(pts) < minimo_puntos:
        return defecto, 0.9, "defecto"
    W = sum(w for *_, w in pts)
    mx = sum(x * w for x, _, w in pts) / W
    my = sum(y * w for _, y, w in pts) / W
    sxx = sum(w * (x - mx) ** 2 for x, _, w in pts)
    if sxx < 1e-4:      # todos al mismo precio: no se puede medir la pendiente
        return defecto, 0.9, "defecto"
    b = sum(w * (x - mx) * (y - my) for x, y, w in pts) / sxx
    res = [w * (y - (my + b * (x - mx))) ** 2 for x, y, w in pts]
    sigma = math.sqrt(sum(res) / W) if W else 0.9
    if not (1.0 <= b <= 15.0):      # pendiente sin sentido económico (más barato no tarda más)
        return defecto, max(0.4, min(sigma, 1.5)), "defecto"
    # mezcla con el defecto según cantidad de datos
    k = len(pts) / (len(pts) + 20)
    return k * b + (1 - k) * defecto, max(0.4, min(sigma, 1.5)), "aprendido"


def dias_para(ratio: float, dias_mediana: float, b: float) -> float:
    """Días esperados para vender a `ratio` × mediana."""
    return dias_mediana * (ratio ** b)


def ratio_para_dias(dias: float, dias_mediana: float, b: float) -> float:
    return (dias / dias_mediana) ** (1 / b)


def prob_en(dias_objetivo: float, dias_esperados: float, sigma: float) -> float:
    """P(vender en ≤ dias_objetivo) con días lognormales centrados en dias_esperados."""
    if dias_esperados <= 0:
        return 1.0
    return phi((math.log(dias_objetivo) - math.log(dias_esperados)) / sigma)


def redondear_precio(p: float | None) -> float | None:
    """Redondeo comercial: < 50 € a 0,5; < 200 € a 1; si no, a 5."""
    if p is None:
        return None
    if p < 50:
        return round(p * 2) / 2
    if p < 200:
        return float(round(p))
    return float(round(p / 5) * 5)
