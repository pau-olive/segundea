"""Respuestas al comprador en español natural, sin IA: cortas, variadas y con los datos reales del artículo.

Cada respuesta se monta con trozos elegidos al azar (semilla por conversación y turno) evitando repetir los
ya usados en esa conversación. Reutiliza los ayudantes del redactor del negociador.

`responder_temas(temas, art, ctx, rng, usadas)` → (texto, temas_sin_respuesta)
`redactar(accion, ctx, rng, usadas)` → texto
"""
from ..negociador.redactor import _e, _elige, _junta
from .articulo import ACCESORIOS, GRADOS, GRAVES, PROBLEMA_TEXTO

SALUDOS = ["Hola!", "Buenas!", "Hola, qué tal?", "Hola :)", "Buenas, qué tal."]
DISPONIBLE = ["Sí, sigue disponible.", "Sí, aún lo tengo.", "Sigue disponible, sí.", "Sí, todavía está a la venta.",
              "Sí, está disponible."]
ENVIO = ["Sí, lo envío por Wallapop.", "Sí, hago envío por Wallapop, va protegido.",
         "Claro, con envío Wallapop: lo compras desde la app y te lo mando.", "Sí, envío por la app de Wallapop sin problema.",
         "Sí, envío con Wallapop a toda España."]
RECOGIDA = ["Se puede recoger en mano por la zona de {ciudad}.", "Sí, por {ciudad} podemos quedar.",
            "Sí, estoy por {ciudad}, se puede recoger.", "Sí, se puede recoger por {ciudad}."]
RECOGIDA_COLA = ["El sitio exacto lo concretamos por aquí.", "El punto lo concretamos por aquí cuando quieras.",
                 "Si te va mejor, también te lo puedo enviar por Wallapop.", ""]
PAGO = ["Todo por la app: le das a comprar con envío y listo, el pago va protegido por Wallapop.",
        "Por Wallapop: compras con envío desde la app y el pago queda protegido hasta que lo recibes.",
        "Desde la propia app, con envío Wallapop. Así vas protegido."]
GARANTIA = ["Con la compra por Wallapop vas protegido: si no llega como en el anuncio, te devuelven el dinero.",
            "Si lo compras por la app tienes la protección de Wallapop: si algo no está como se describe, reclamas y te devuelven el dinero."]
FUNCIONA_OK = ["Sí, funciona todo bien.", "Sí, todo funciona perfectamente.", "Todo funciona bien, sí.",
               "Sí, va perfecto."]
ARREGLOS = {"joystick_drift": "le he cambiado el joystick, así que nada de drift",
            "limpieza_pasta": "le he hecho limpieza a fondo y pasta térmica nueva",
            "limpieza_estetica": "le he hecho una limpieza a fondo",
            "cargador_cable": "le he puesto cargador y cable",
            "reset_fabrica": "está restaurado de fábrica y actualizado",
            "lego_piezas": "le he completado las piezas que faltaban"}
MOTIVO = ["Ya no lo necesito, por eso lo vendo.", "Lo vendo porque ya no lo necesito."]
FOTOS = ["Claro, en un rato te hago más fotos y te las paso.", "Sí, ahora no lo tengo a mano, luego te hago fotos y te las mando.",
         "Claro, te hago alguna foto más en cuanto pueda."]
NO_SABE = ["Lo miro y te digo.", "Déjame que lo mire y te digo.", "Ahora no te sé decir, lo compruebo y te contesto.",
           "Eso lo miro y te digo en un rato."]
NO_SABE_TEMA = {"factura": "lo de la factura", "bateria": "lo de la batería", "libre": "si es libre",
                "completo": "si está completo", "estado": "lo del estado", "funciona": "eso", "recogida": "lo de recoger",
                "incluye": "lo que incluye", None: "eso"}
NO_SABE_TEMA_COLA = ["lo miro y te digo.", "lo compruebo y te digo.", "te lo confirmo en un rato."]

CONTRA = ["Te lo puedo dejar en {p} €.", "Por {p} € te lo dejo.", "Podría dejártelo en {p} €.", "¿Te va bien {p} €?",
          "Lo puedo bajar a {p} €.", "Te lo dejo en {p} € si te encaja."]
CONTRA_COLA = ["Si te encaja, hazme la oferta por la app y te la acepto.", "Con envío Wallapop.", "",
               "Si te cuadra, mándame la oferta por Wallapop.", ""]
RIDICULA = ["Uf, {o} € es muy poco para lo que es.", "Gracias por la oferta, pero {o} € se queda bastante lejos.",
            "{o} € no me sale, lo siento.", "Es muy poco, la verdad, {o} € no lo cubre.",
            "Agradezco la oferta, pero por {o} € no puedo."]
BAJA = ["A {o} € no llego,", "{o} € se me queda corto,", "Por {o} € no puedo,", "{o} € es un poco justo,"]
BAJA_CONTRA = ["te lo podría dejar en {p} €.", "lo que sí puedo es {p} €.", "pero te lo dejo en {p} €.",
               "¿qué tal {p} €?"]
TOPE = ["{p} € es lo mínimo, de verdad que más no puedo bajar.", "Lo siento, por debajo de {p} € no lo vendo.",
        "Más no puedo bajar: {p} € es mi último precio.", "{p} € es ya lo más bajo que puedo dejarlo."]
FIJO = ["El precio ya está muy ajustado, lo dejo en {p} €.", "Está ya bastante ajustado de precio, {p} € es lo que pido.",
        "Lo tengo ya al mínimo, {p} €."]
TOPE_COLA = ["Si te cuadra, es tuyo.", "", "Si te interesa, me dices.", "Si te va bien, cómpralo por la app."]
ACEPTAR = ["Vale, {p} € y es tuyo.", "Venga, trato: {p} €.", "Hecho, {p} €.", "Perfecto, te lo dejo en {p} €.",
           "Vale, por {p} € te lo quedas."]
ACEPTAR_COLA = ["Hazme la oferta de {p} € por la app y te la acepto.", "Mándame la oferta de {p} € por Wallapop y la acepto al momento.",
                "Envíame la oferta de {p} € por la app y lo reservo para ti."]
COMPRA_DIRECTA = ["Cómpralo directamente por la app con envío y lo preparo.", "Dale a comprar en la app y te lo preparo para el envío.",
                  "Si quieres, cómpralo por Wallapop y te lo mando enseguida."]
COMPRA_HECHA = ["Genial, gracias! Lo preparo y te lo envío lo antes posible.", "Perfecto, gracias! En cuanto lo vea lo preparo para el envío.",
                "Muchas gracias! Lo dejo listo y te lo mando cuanto antes."]
SALUDO = ["Hola! Dime.", "Buenas! Dime, ¿qué necesitas saber?", "Hola, ¿qué tal? Dime.", "Hola! Sigue disponible, dime."]
GRACIAS = ["A ti!", "De nada, cualquier cosa me dices.", "Nada! Para lo que necesites.", "A ti, cualquier cosa me escribes."]
RECHAZA = ["Vale, sin problema. Si cambias de idea, aquí lo tienes.", "Entendido, gracias igualmente!",
           "Ok, gracias por escribir. Si te animas, me dices."]
SEGURIDAD = ["Prefiero hacerlo todo por Wallapop, con su envío y su protección: así vamos los dos seguros.",
             "Por fuera de la app no, lo siento. Si lo compras por Wallapop con envío, te lo mando enseguida.",
             "Mejor todo por la app, que va protegido. Si te interesa, cómpralo por Wallapop y lo preparo.",
             "Lo siento, solo vendo por Wallapop, con su pago y envío protegidos."]
VENDIDO = ["Lo siento, ya está vendido.", "Vaya, ya se vendió, lo siento!", "Lo siento, ya no está disponible."]


def _cosa(art: dict) -> str:
    return {"consolas": "la consola", "moviles": "el móvil", "lego": "el set"}.get(art.get("nicho"), "el artículo")


def _incluye(art: dict, rng) -> str:
    ex = art.get("extras") or {}
    trozos = []
    nicho = art.get("nicho")
    if nicho == "consolas":
        if ex.get("mandos"):
            trozos.append("un mando" if ex["mandos"] == 1 else f"{ex['mandos']} mandos")
        if ex.get("juegos"):
            trozos.append("un juego" if ex["juegos"] == 1 else f"{ex['juegos']} juegos")
    if nicho == "lego":
        if ex.get("minifiguras"):
            trozos.append(f"las {ex['minifiguras']} minifiguras")
        if ex.get("instrucciones"):
            trozos.append("las instrucciones")
    trozos += [ACCESORIOS.get(a, a) for a in ex.get("accesorios") or []]
    if ex.get("caja"):
        trozos.append("la caja original")
    if not trozos:
        return rng.choice(["Lo que sale en las fotos.", "Lo que ves en las fotos."]) + " " + \
            rng.choice(["Si buscas algo concreto, pregúntame.", "Si te falta algo concreto, dime."])
    lista = trozos[0] if len(trozos) == 1 else ", ".join(trozos[:-1]) + " y " + trozos[-1]
    base = rng.choice([f"Incluye {_cosa(art)} con {lista}.", f"Va {_cosa(art)} con {lista}.", f"Lleva {lista}."])
    if nicho == "lego" and ex.get("instrucciones") is False:
        base += " Sin instrucciones."
    if ex.get("caja") is False:
        base += " Sin caja."
    return base


def _funciona(art: dict, rng, u) -> str | None:
    problemas = art.get("problemas") or []
    if any(p in GRAVES and p not in PROBLEMA_TEXTO for p in problemas):
        return None
    leves = [PROBLEMA_TEXTO[p] for p in problemas if p in PROBLEMA_TEXTO]
    if leves:
        return rng.choice(["Funciona bien; lo único, ", "Va bien, solo que "]) + leves[0] + "."
    base = _elige(rng, FUNCIONA_OK, u, "fu")
    if art.get("arreglo_id") in ARREGLOS:
        base = _junta(base, "Además " + ARREGLOS[art["arreglo_id"]] + ".")
    return base


def _bateria(art: dict, rng) -> str | None:
    ex = art.get("extras") or {}
    if art.get("nicho") == "lego":
        return "No lleva batería, es un set de Lego :)"
    if ex.get("bateria_cambiada"):
        return rng.choice(["La batería es nueva, cambiada hace poco.", "Tiene la batería recién cambiada."])
    if ex.get("bateria"):
        t = rng.choice([f"La batería está al {ex['bateria']} % de salud.", f"Tiene la batería al {ex['bateria']} %.",
                        f"Salud de batería: {ex['bateria']} %."])
        if ex.get("ciclos"):
            t += f" Lleva {ex['ciclos']} ciclos."
        return t
    return None


def respuesta_tema(tema: str, art: dict, ctx: dict, rng, u: set) -> tuple[str | None, bool]:
    """(texto, pasa_a_humano). texto None = no lo sabemos."""
    ex = art.get("extras") or {}
    if tema == "disponible":
        return _elige(rng, DISPONIBLE, u, "di"), False
    if tema == "envio":
        return _elige(rng, ENVIO, u, "en"), False
    if tema == "recogida":
        ciudad = (ctx.get("zona") or {}).get("ciudad")
        if not ciudad:
            return None, True
        return _junta(_elige(rng, RECOGIDA, u, "re").format(ciudad=ciudad), _elige(rng, RECOGIDA_COLA, u, "rc")), False
    if tema == "incluye":
        return _incluye(art, rng), False
    if tema == "funciona":
        t = _funciona(art, rng, u)
        return t, t is None
    if tema == "estado":
        if art.get("grado") in GRADOS:
            t = _elige(rng, GRADOS[art["grado"]], u, "gr")
            return t[0].upper() + t[1:] + ".", False
        return None, True
    if tema == "bateria":
        t = _bateria(art, rng)
        return t, t is None
    if tema == "factura":
        if ex.get("factura"):
            return rng.choice(["Sí, tiene factura.", "Sí, tengo el ticket de compra."]), False
        return None, True
    if tema == "garantia":
        if ex.get("garantia"):
            hasta = f" hasta {ex['garantia_hasta']}" if ex.get("garantia_hasta") else ""
            return f"Sí, aún tiene garantía{hasta}. " + rng.choice(GARANTIA), False
        return _elige(rng, GARANTIA, u, "ga"), False
    if tema == "fotos":
        return _elige(rng, FOTOS, u, "fo"), True          # las fotos las hace Pau
    if tema == "pago":
        return _elige(rng, PAGO, u, "pa"), False
    if tema == "libre":
        if ex.get("libre"):
            return rng.choice(["Sí, es libre para cualquier compañía.", "Sí, está libre de operador."]), False
        return None, True
    if tema == "completo":
        if ex.get("completo") is True:
            return rng.choice(["Sí, está completo.", "Completo, no le falta ninguna pieza."]), False
        return None, True
    if tema == "motivo":
        return _elige(rng, MOTIVO, u, "mo"), False
    return None, True


def responder_temas(temas: list[str], art: dict, ctx: dict, rng, usadas: set) -> tuple[str, list[str], bool]:
    """Contesta hasta 4 temas en un mensaje. → (texto, temas_sin_respuesta, pasa_a_humano)."""
    trozos, faltan, humano = [], [], False
    for tema in temas[:4]:
        t, h = respuesta_tema(tema, art, ctx, rng, usadas)
        humano = humano or h
        if t:
            trozos.append(t)
        else:
            faltan.append(tema)
    if faltan:
        if trozos:
            que = NO_SABE_TEMA.get(faltan[0], "lo otro")
            trozos.append(rng.choice([f"Y {que}, ", f"{que[0].upper() + que[1:]}, "]) + _elige(rng, NO_SABE_TEMA_COLA, usadas, "nc"))
        else:
            trozos.append(_elige(rng, NO_SABE, usadas, "ns"))
    return _junta(*trozos), faltan, humano


def redactar(accion: str, ctx: dict, rng, usadas: set | None = None) -> str:
    u = usadas if usadas is not None else set()
    p = _e(ctx["precio"]) if ctx.get("precio") is not None else None
    o = _e(ctx["cifra"]) if ctx.get("cifra") is not None else None
    if accion == "contraofertar":
        if ctx.get("ridicula") and o:
            return _junta(_elige(rng, RIDICULA, u, "ri").format(o=o), _elige(rng, CONTRA, u, "co").format(p=p),
                          _elige(rng, CONTRA_COLA, u, "cq").format(p=p))
        if o:
            return _junta(_elige(rng, BAJA, u, "ba").format(o=o), _elige(rng, BAJA_CONTRA, u, "bc").format(p=p),
                          _elige(rng, CONTRA_COLA, u, "cq").format(p=p))
        return _junta(_elige(rng, CONTRA, u, "co").format(p=p), _elige(rng, CONTRA_COLA, u, "cq").format(p=p))
    if accion == "tope":
        lista = FIJO if ctx.get("sin_margen") else TOPE
        pre = _elige(rng, RIDICULA, u, "ri").format(o=o) if ctx.get("ridicula") and o else ""
        return _junta(pre, _elige(rng, lista, u, "tp").format(p=p), _elige(rng, TOPE_COLA, u, "tc"))
    if accion == "aceptar":
        if ctx.get("precio_publicado") is not None and ctx.get("precio") is not None \
                and float(ctx["precio"]) >= float(ctx["precio_publicado"]):
            return _junta(rng.choice(["Perfecto!", "Genial!", "Vale!"]), _elige(rng, COMPRA_DIRECTA, u, "cd"))
        return _junta(_elige(rng, ACEPTAR, u, "ac").format(p=p), _elige(rng, ACEPTAR_COLA, u, "aq").format(p=p))
    if accion == "compra_hecha":
        return _elige(rng, COMPRA_HECHA, u, "ch")
    if accion == "saludo":
        return _elige(rng, SALUDO, u, "sa")
    if accion == "gracias":
        return _elige(rng, GRACIAS, u, "gc")
    if accion == "rechaza":
        return _elige(rng, RECHAZA, u, "rz")
    if accion == "seguridad":
        return _elige(rng, SEGURIDAD, u, "se")
    if accion == "vendido":
        return _elige(rng, VENDIDO, u, "ve")
    return _elige(rng, NO_SABE, u, "ns")


def saludo(rng, usadas: set) -> str:
    return _elige(rng, SALUDOS, usadas, "hs")
