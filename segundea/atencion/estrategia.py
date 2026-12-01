"""Regateo como VENDEDOR (puro, sin base de datos).

Reglas fijas:
- nunca se acepta ni se contraoferta por debajo del suelo (precio mínimo aceptable del artículo);
- contraofertas escalonadas hacia abajo desde el precio publicado, cada bajada más pequeña que la anterior,
  y solo un escalón por mensaje del comprador (aunque ofrezca una miseria);
- oferta ridícula (< 60 % de lo publicado) → respuesta educada con contraoferta;
- si ofrece lo que pedimos ahora (o casi, o más que el siguiente escalón) → aceptar.
"""
import math

from ..negociador.estrategia import redondear, margen_aceptable

RIDICULA = 0.60


def suelo_redondeado(suelo: float) -> float:
    """El suelo siempre hacia arriba (cifra de persona), para no quedarnos por debajo."""
    return redondear(float(suelo), "arriba")


def escalera(publicado: float, suelo: float) -> list[float]:
    """[bajada1, bajada2, (bajada3)] desde lo publicado hasta el suelo, con bajadas decrecientes.
    Lista vacía si no hay margen (suelo ≥ publicado)."""
    p, s = float(publicado), suelo_redondeado(suelo)
    hueco = p - s
    if hueco < 1:
        return []
    if hueco >= max(30, 0.15 * p):
        partes = [0.45, 0.30, 0.25]
    elif hueco >= max(8, 0.05 * p):
        partes = [0.6, 0.4]
    else:
        partes = [1.0]
    pasos, acum, previo = [], p, p
    for i, parte in enumerate(partes):
        acum -= hueco * parte
        v = s if i == len(partes) - 1 else max(s, redondear(acum, "arriba"))
        if v < previo:
            pasos.append(v)
            previo = v
    # bajadas decrecientes también tras redondear
    for i in range(1, len(pasos)):
        antes = pasos[i - 2] if i >= 2 else p
        if pasos[i - 1] - pasos[i] > antes - pasos[i - 1] and i < len(pasos) - 1:
            pasos[i] = max(s, redondear(pasos[i - 1] - (antes - pasos[i - 1]) * 0.7, "arriba"))
    salida = []
    for v in pasos:
        if v >= s and (not salida or v < salida[-1]):
            salida.append(v)
    if salida and salida[-1] != s:
        salida.append(s)
    return salida


def siguiente(esc: list[float], actual: float | None) -> float | None:
    """Primer escalón por debajo de nuestra última cifra (None si ya estamos en el suelo)."""
    ref = actual if actual is not None else math.inf
    return next((v for v in esc if v < ref - 0.01), None)


def decidir_oferta(cifra: float, publicado: float, suelo: float, esc: list[float], actual: float | None) -> dict:
    """Qué hacer ante una cifra del comprador.
    → {"accion": "aceptar"|"contraofertar"|"tope", "precio": n, "ridicula": bool, "motivo": ".."}"""
    cifra, publicado = float(cifra), float(publicado)
    s = suelo_redondeado(suelo)
    cur = float(actual) if actual is not None else publicado
    ridicula = cifra < RIDICULA * publicado
    if cifra >= publicado:
        return {"accion": "aceptar", "precio": publicado, "ridicula": False, "motivo": "ofrece lo publicado o más"}
    if cifra >= cur - 0.01 and cifra >= s:
        return {"accion": "aceptar", "precio": cifra, "ridicula": False, "motivo": "ofrece nuestra última cifra"}
    nxt = siguiente(esc, cur)
    if nxt is None:
        if cifra >= s:
            return {"accion": "aceptar", "precio": cifra, "ridicula": False, "motivo": "por encima del suelo"}
        return {"accion": "tope", "precio": max(s, min(cur, publicado)), "ridicula": ridicula,
                "motivo": "ya estamos en el mínimo"}
    if cifra >= nxt - 0.01:
        return {"accion": "aceptar", "precio": cifra, "ridicula": False, "motivo": "más que nuestro siguiente escalón"}
    if cifra >= s and not ridicula and (nxt - cifra) <= margen_aceptable(cifra):
        return {"accion": "aceptar", "precio": cifra, "ridicula": False, "motivo": "diferencia pequeña"}
    return {"accion": "contraofertar", "precio": nxt, "ridicula": ridicula,
            "motivo": "oferta ridícula" if ridicula else ("por debajo del suelo" if cifra < s else "escalón siguiente")}


def decidir_regateo(publicado: float, suelo: float, esc: list[float], actual: float | None) -> dict:
    """«¿Precio final?», «¿me lo dejas en algo menos?» sin cifra: un escalón más (o el mínimo si ya estamos)."""
    cur = float(actual) if actual is not None else float(publicado)
    nxt = siguiente(esc, cur)
    if nxt is None:
        return {"accion": "tope", "precio": cur if esc else float(publicado), "ridicula": False,
                "motivo": "sin margen" if not esc else "ya estamos en el mínimo"}
    return {"accion": "contraofertar", "precio": nxt, "ridicula": False, "motivo": "pide rebaja"}
