"""Estrategia de precio (pura, sin base de datos): límites, escalera de ofertas y decisión de cada paso.

Reglas fijas:
- nunca se ofrece ni se acepta por encima del máximo (ni por encima de lo que pide el vendedor);
- 2-3 subidas como mucho, cada una más pequeña que la anterior;
- si no hay acuerdo, despedida educada (y solo se reintenta si el anuncio baja de precio).
"""
import math


def redondear(v: float, hacia: str = "abajo") -> float:
    """Cifra «de persona»: 37, 85, 140, 315... (múltiplos de 5 desde 60, de 10 desde 600)."""
    paso = 1 if v < 60 else (5 if v < 600 else 10)
    f = math.floor if hacia == "abajo" else (math.ceil if hacia == "arriba" else round)
    return float(f(v / paso) * paso)


def limites(apertura: float | None, maximo: float | None, pedido: float, tope_articulo: float | None = None
            ) -> tuple[float, float]:
    """Apertura y máximo efectivos. La apertura y el máximo los calcula `segundea.oportunidades`
    (márgenes por nicho, `rent_objetivo`): aquí solo se respetan, con los candados de siempre
    (nunca por encima de lo pedido, del máximo ni de `tope_articulo`). Si faltan, se pide la apertura
    a oportunidades y, como último recurso, una aproximación prudente."""
    pedido = float(pedido)
    m = float(maximo) if maximo else pedido * 0.85
    m = min(m, pedido)
    if tope_articulo:
        m = min(m, float(tope_articulo))
    if apertura:
        a = float(apertura)
    else:
        try:
            from ..oportunidades import calculo as K
            a = K.apertura_de(pedido, m, K.descuento_apertura(dias_publicado=None, bajadas=False,
                                                               favoritos=None, conversaciones=None))
        except Exception:
            a = m * 0.82
    # nunca 0 €: por debajo de 1 € el redondeo «de persona» se comería la oferta
    a = max(redondear(min(a, m)), min(1.0, m))
    m = redondear(m) if redondear(m) >= a else a
    return a, m


def escalera(apertura: float, maximo: float) -> list[float]:
    """[apertura, subida1, subida2, (subida3)] con subidas decrecientes; la última = máximo redondeado."""
    a, m = float(apertura), float(maximo)
    hueco = m - a
    if hueco < 1:
        return [a]
    if hueco >= max(30, 0.15 * m):
        partes = [0.5, 0.3, 0.2]
    elif hueco >= max(8, 0.05 * m):
        partes = [0.6, 0.4]
    else:
        partes = [1.0]
    pasos, acum = [a], a
    for i, p in enumerate(partes):
        acum += hueco * p
        v = m if i == len(partes) - 1 else redondear(acum)
        if v > pasos[-1]:
            pasos.append(v)
    # garantizar subidas decrecientes tras el redondeo
    for i in range(2, len(pasos)):
        if pasos[i] - pasos[i - 1] >= pasos[i - 1] - pasos[i - 2]:
            pasos[i - 1] = redondear(pasos[i - 2] + (pasos[i] - pasos[i - 2]) * 0.6, "arriba")
            pasos[i - 1] = min(pasos[i - 1], pasos[i] - 1)
    return [p for i, p in enumerate(pasos) if i == 0 or p > pasos[i - 1]]


def margen_aceptable(cifra: float) -> float:
    """Diferencia tan pequeña que regatear más queda feo."""
    return max(5.0, 0.04 * cifra)


def decidir(ctx: dict, lectura: dict, evaluacion: dict | None = None) -> dict:
    """Siguiente paso de la negociación.

    ctx: {"fase","pedido","maximo","escalera","paso","oferta","tope_dicho","repreguntado","ultima_cifra"}
    lectura: salida de lector.leer (o de la IA). evaluacion: salida de preguntas.evaluar (fase de preguntas).
    Devuelve {"accion", "precio", "estado", "fase", "motivo", "cambios": {...ctx}} — `accion` es lo que
    redacta el redactor ('oferta','subida','tope','aceptar','confirmar','despedida','descartar',
    'repreguntar','responder','esperar','vendido','humano_estafa','humano_mano','humano_pregunta').
    """
    it = lectura["intencion"]
    fase = ctx.get("fase") or "preguntas"
    pedido, maximo = float(ctx["pedido"]), float(ctx["maximo"])
    esc = list(ctx.get("escalera") or [])
    paso = ctx.get("paso", -1)
    oferta = ctx.get("oferta")
    cambios: dict = {}

    def r(accion, estado, precio=None, motivo=None, nueva_fase=None):
        if precio is not None:
            precio = min(float(precio), maximo, pedido)       # candado: jamás por encima
        return {"accion": accion, "estado": estado, "precio": precio, "motivo": motivo,
                "fase": nueva_fase or fase, "cambios": cambios}

    # ── Lo que manda siempre a Pau ──
    if it == "pago_fuera":
        return r("humano_estafa", "humano", motivo="posible estafa: pide pagar o hablar fuera de Wallapop")
    if it == "en_mano":
        return r("humano_mano", "humano", motivo="quiere quedar en mano")
    if it == "vendido":
        return r("vendido", "perdida", motivo="vendido o reservado a otro", nueva_fase="fin")

    if lectura.get("cifra") is not None:
        cambios["ultima_cifra"] = float(lectura["cifra"])

    # ── Fase 1: preguntas de estado ──
    if fase == "preguntas":
        if it == "pregunta" and not lectura.get("pregunta"):
            return r("humano_pregunta", "humano", motivo="pregunta que el bot no sabe contestar")
        ev = evaluacion or {"problemas": [], "criticas_sin_responder": []}
        from .preguntas import aplicar
        nuevo_max, motivo = aplicar(maximo, ev["problemas"])
        if nuevo_max is None:
            return r("descartar", "perdida", motivo=motivo, nueva_fase="fin")
        if ev["criticas_sin_responder"] and not ctx.get("repreguntado") and it not in ("contraoferta", "rechaza"):
            cambios["repreguntado"] = True
            cambios["preguntas"] = ev["criticas_sin_responder"]
            return r("repreguntar", "preguntando")
        if nuevo_max < maximo:
            a0 = esc[0] if esc else nuevo_max * 0.82
            a, m = limites(min(a0, nuevo_max * 0.85), nuevo_max, pedido)
            cambios["maximo"] = maximo = m
            esc = escalera(a, m)
            cambios["escalera"] = esc
        cifra = lectura.get("cifra")
        if cifra is not None and cifra <= esc[0]:
            return r("aceptar", "cerrada", cifra, nueva_fase="cerrada")
        cambios["paso"] = 0
        return r("oferta", "ofertado", esc[0], nueva_fase="oferta")

    # ── Fases 2-3: oferta y contraoferta ──
    siguiente = esc[paso + 1] if paso + 1 < len(esc) else None
    es_ultimo = siguiente is not None and paso + 2 >= len(esc)

    def subir(motivo=None):
        cambios["paso"] = paso + 1
        if es_ultimo:
            cambios["tope_dicho"] = True
            return r("tope", "contraoferta", siguiente, motivo, "final")
        return r("subida", "contraoferta", siguiente, motivo, "contraoferta")

    if it == "acepta":
        if oferta is None:
            return r("humano_pregunta", "humano", motivo="dice que sí pero no hay oferta")
        return r("confirmar", "cerrada", oferta, nueva_fase="cerrada")

    if it == "contraoferta":
        c = float(lectura["cifra"])
        if c >= pedido:                               # repite lo que pide: es un «no bajo»
            it = "rechaza"
        elif oferta is not None and c <= oferta:
            return r("confirmar", "cerrada", c, nueva_fase="cerrada")
        elif c <= maximo:
            if siguiente is None or c <= siguiente or (oferta is not None and c - oferta <= margen_aceptable(c)):
                return r("aceptar", "cerrada", c, nueva_fase="cerrada")
            return subir()
        else:
            if siguiente is not None:
                return subir()
            if not ctx.get("tope_dicho"):
                cambios["tope_dicho"] = True
                return r("tope", "contraoferta", oferta, nueva_fase="final")
            return r("despedida", "perdida", motivo="no llega a nuestro máximo", nueva_fase="fin")

    if it == "rechaza":
        if pedido <= maximo:
            return r("aceptar", "cerrada", pedido, nueva_fase="cerrada")
        if not ctx.get("tope_dicho") and esc and (oferta is None or esc[-1] > oferta):
            cambios["paso"] = len(esc) - 1
            cambios["tope_dicho"] = True
            return r("tope", "contraoferta", esc[-1], nueva_fase="final")
        return r("despedida", "perdida", motivo="no baja de precio", nueva_fase="fin")

    if it == "espera":
        return r("esperar", ctx.get("estado") or "ofertado")
    if it == "pregunta" and lectura.get("pregunta"):
        return r("responder", ctx.get("estado") or "ofertado", oferta)
    return r("humano_pregunta", "humano", motivo="respuesta que el bot no entiende")
