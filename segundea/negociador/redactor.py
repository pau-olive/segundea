"""Mensajes en español natural, sin IA. Cada mensaje se monta con trozos elegidos al azar
(semilla por negociación y turno, para que sea reproducible) y se evita repetir un texto ya usado.

`redactar(accion, ctx, rng, usadas)` → str | None
ctx: {"precio","precio_mercado","nicho","titulo","preguntas":[ids],"problemas":[...],"envio":bool,
      "pregunta": 'pago'|'envio'|..., "oferta_anterior", "pedido"}
"""
from .preguntas import texto_pregunta


def _e(v) -> str:
    """Precio como lo escribe una persona: 150, 92,50."""
    v = float(v)
    return str(int(v)) if v == int(v) else f"{v:.2f}".replace(".", ",")


SALUDOS = ["Hola!", "Hola, buenas.", "Buenas!", "Hola, qué tal?", "Hola :)", "Buenas, qué tal.", "Hey, hola."]
INTERES = ["Me interesa {cosa}.", "¿Sigue disponible {cosa}?", "Estoy interesado en {cosa}.",
           "Me encaja bastante {cosa}.", "Le tengo echado el ojo a {cosa}.", "Busco justo {cosa}."]
COSAS = {"consolas": ["la consola", "la consola que tienes"], "moviles": ["el móvil", "el teléfono"],
         "lego": ["el set", "el Lego"], None: ["lo que vendes", "el artículo"]}
PAGO = ["Si te va bien lo compro por Wallapop con envío y te llega el pago en cuanto lo entregues.",
        "Te lo pago por la app con envío Wallapop, sin líos.",
        "Pago al momento por Wallapop, con su envío protegido.",
        "Lo hago todo por la app: compra con envío y listo.",
        "Te hago la compra con envío Wallapop hoy mismo."]
HOY = ["Puedo hacer la compra hoy mismo.", "Si te encaja, lo cerramos hoy.", "Lo compro hoy si quieres.",
       "Te hago la compra ahora en un rato.", ""]
MERCADO = ["Mirando lo que se está vendiendo, anda sobre {m}.", "Por lo que veo se están vendiendo a unos {m}.",
           "Los que se venden de verdad salen por {m} más o menos.", "He mirado y se están cerrando ventas sobre {m}."]
OFERTA = ["Te podría ofrecer {p} €.", "¿Te parecerían bien {p} €?", "Te ofrezco {p} €.", "¿Lo dejarías en {p} €?",
          "¿Qué te parece {p} €?", "Podría darte {p} €.", "¿Aceptarías {p} €?"]
DEFECTO = ["Teniendo en cuenta {d}, ", "Contando con {d}, "]
FRASE_PROBLEMA = {"drift": "lo del drift", "joycon_drift": "lo del drift de los joycon", "ruido": "lo del ruido",
                  "mandos": "que no lleva mando", "originales": "que tiene piezas no originales",
                  "factura": "que no tiene factura", "completo": "las piezas que pueden faltar",
                  "instrucciones": "que no lleva instrucciones", "caja": "que no tiene caja"}
SUBIDA = ["Vale, puedo subir a {p} €.", "Venga, te subo a {p} €.", "Hago un esfuerzo: {p} €.", "Puedo llegar a {p} €.",
          "Te subo un poco, {p} €.", "¿Y {p} €? Así nos acercamos."]
SUBIDA_COLA = ["¿Te encaja?", "¿Qué me dices?", "¿Lo cerramos así?", "", "¿Te vale?", "Así lo pago ya."]
TOPE = ["Lo máximo que puedo llegar es {p} €, más no me sale.", "Mi tope es {p} €, de verdad que no puedo más.",
        "Más de {p} € no puedo, lo siento. Si te vale, lo compro ya.", "Puedo llegar a {p} € como mucho.",
        "{p} € es lo máximo que puedo pagar por él."]
ACEPTAR = ["Vale, {p} € me parece bien. Trato hecho.", "Venga, {p} € y lo cerramos.", "Perfecto, por {p} € me lo quedo.",
           "Hecho, {p} €.", "Vale, me va bien {p} €. Trato."]
CONFIRMAR = ["Genial! Trato hecho entonces, {p} €.", "Perfecto, {p} € entonces.", "Genial, pues {p} €.",
             "Muy bien, quedamos en {p} €.", "Estupendo, {p} € entonces."]
CIERRE_COMPRA = ["Ahora en un rato te hago la compra por Wallapop.", "Te hago la compra con envío en breve.",
                 "En nada te mando la compra por la app.", "Te hago la compra por la app en un ratito."]
DESPEDIDA = ["Vale, lo entiendo. Gracias igualmente y suerte con la venta!",
             "Entendido, no pasa nada. Si cambias de idea, aquí estoy. Suerte!",
             "Ok, sin problema. Gracias por contestar y mucha suerte.",
             "Vale, lo dejamos aquí entonces. Gracias y que vaya bien la venta!",
             "Nada, gracias por tu tiempo. Si al final te interesa, me escribes."]
DESCARTAR = ["Vale, gracias por decírmelo. Con eso prefiero no arriesgarme, pero suerte con la venta!",
             "Ah vale, gracias por la sinceridad. Lo busco en mejor estado, suerte!",
             "Entendido, gracias. Busco uno sin eso, pero que vaya bien!",
             "Gracias por avisar. Así no me encaja, pero suerte con la venta."]
VENDIDO = ["Vaya, pues nada. Gracias igualmente!", "Ah ok, gracias por avisar!", "Vale, una pena. Gracias!"]
REPREGUNTAR = ["Perdona, una cosa más: {q}", "Gracias! Y {q}", "Vale! Solo me falta saber: {q}", "Genial. Por cierto, {q}"]
ESPERAR = ["Vale, sin prisa. Me dices.", "Claro, piénsalo y me dices.", "Ok, cuando sepas algo me dices.", "Perfecto, me dices."]
ESTAFA = ["Prefiero hacerlo todo por Wallapop, con su envío y su protección. Si te parece bien, te hago la compra por la app.",
          "Mejor por la app, así vamos los dos protegidos. Te hago la compra con envío Wallapop.",
          "Por fuera no, lo siento. Por Wallapop con envío te lo compro sin problema."]
RESPUESTAS = {
    "pago": ["Te lo pago por Wallapop: hago la compra con envío y el dinero te llega cuando lo entregas.",
             "Por la propia app, con envío Wallapop. Lo cobras en cuanto se entrega."],
    "envio": ["Con envío Wallapop: tú lo dejas en el punto o te lo recogen, y listo.",
              "Por envío de Wallapop, que lo cubre todo."],
    "porque": ["Es lo que veo que se vende de verdad, no lo que se pide.", "Lo he mirado con las ventas que se cierran, no con lo que se anuncia."],
    "interes": ["Sí, sigo interesado!", "Sí sí, me sigue interesando."],
    "hora": ["Hoy mismo si te va bien.", "En cuanto me digas, hoy mismo."],
}


def _minuscula(frase: str) -> str:
    """Primera letra en minúscula (también tras «¿»), para encajar la frase a media oración."""
    i = 1 if frase.startswith("¿") else 0
    return frase[:i] + frase[i:i + 1].lower() + frase[i + 1:]


def _elige(rng, lista, usadas: set, clave: str):
    opciones = [x for x in lista if f"{clave}:{x}" not in usadas] or lista
    x = rng.choice(opciones)
    usadas.add(f"{clave}:{x}")
    return x


def _junta(*trozos) -> str:
    return " ".join(t.strip() for t in trozos if t and t.strip())


def redactar(accion: str, ctx: dict, rng, usadas: set | None = None) -> str | None:
    u = usadas if usadas is not None else set()
    p = _e(ctx["precio"]) if ctx.get("precio") is not None else None
    cosa = rng.choice(COSAS.get(ctx.get("nicho"), COSAS[None]))

    if accion == "saludo_preguntas":
        qs = [texto_pregunta(q, rng) for q in ctx.get("preguntas", [])]
        envio = "" if ctx.get("envio", True) else rng.choice(["¿Harías envío por Wallapop?", "¿Lo enviarías por Wallapop?"])
        return _junta(_elige(rng, SALUDOS, u, "s"), _elige(rng, INTERES, u, "i").format(cosa=cosa), *qs, envio)
    if accion == "repreguntar":
        q = _minuscula(texto_pregunta(ctx["preguntas"][0], rng))
        return _elige(rng, REPREGUNTAR, u, "rq").format(q=q)
    if accion == "oferta":
        trozos = []
        if rng.random() < 0.5:
            trozos.append(_elige(rng, ["Gracias!", "Genial, gracias.", "Vale, gracias por responder.", "Perfecto."], u, "g"))
        bajas = [FRASE_PROBLEMA.get(x["id"], "lo de la " + x["motivo"] if x["id"] == "bateria" else "eso")
                 for x in ctx.get("problemas", []) if x.get("efecto") == "bajar"]
        oferta = _elige(rng, OFERTA, u, "o").format(p=p)
        if bajas:
            oferta = _elige(rng, DEFECTO, u, "d").format(d=bajas[0]) + _minuscula(oferta)
        if ctx.get("precio_mercado") and rng.random() < 0.6:
            trozos.append(_elige(rng, MERCADO, u, "m").format(m=_e(ctx["precio_mercado"]) + " €"))
        trozos.append(oferta)
        trozos.append(_elige(rng, PAGO, u, "p"))
        if rng.random() < 0.5:
            trozos.append(_elige(rng, HOY, u, "h"))
        return _junta(*trozos)
    if accion == "subida":
        return _junta(_elige(rng, SUBIDA, u, "sb").format(p=p), _elige(rng, SUBIDA_COLA, u, "sc"))
    if accion == "tope":
        return _elige(rng, TOPE, u, "t").format(p=p)
    if accion == "aceptar":
        return _junta(_elige(rng, ACEPTAR, u, "a").format(p=p), _elige(rng, CIERRE_COMPRA, u, "cc"))
    if accion == "confirmar":
        return _junta(_elige(rng, CONFIRMAR, u, "cf").format(p=p), _elige(rng, CIERRE_COMPRA, u, "cc"))
    if accion == "despedida":
        return _elige(rng, DESPEDIDA, u, "dp")
    if accion == "descartar":
        return _elige(rng, DESCARTAR, u, "ds")
    if accion == "vendido":
        return _elige(rng, VENDIDO, u, "v")
    if accion == "esperar":
        return _elige(rng, ESPERAR, u, "e")
    if accion == "humano_estafa":
        return _elige(rng, ESTAFA, u, "es")
    if accion == "responder":
        base = _elige(rng, RESPUESTAS.get(ctx.get("pregunta"), RESPUESTAS["interes"]), u, "r" + str(ctx.get("pregunta")))
        if p:
            base = _junta(base, rng.choice([f"Mi oferta sigue en {p} €.", f"Lo dicho, {p} € y lo cierro.", f"¿Te van bien {p} €?"]))
        return base
    if accion == "recordatorio":
        return rng.choice(["Hola! ¿Has podido pensarlo?", "Buenas, ¿qué me dices?", "Hola, ¿sigue en venta?",
                           f"Hola! Mi oferta de {p} € sigue en pie, por si te interesa." if p else "Hola! ¿Sigue disponible?"])
    if accion == "rebaja_vista":
        pedido = _e(ctx["pedido"])
        if ctx.get("precio") is not None and float(ctx["precio"]) >= float(ctx["pedido"]):
            return rng.choice([f"Hola de nuevo! He visto que lo has dejado en {pedido} €. Me lo quedo por ese precio, te hago la compra por Wallapop.",
                               f"Hola! Vi la rebaja a {pedido} €. Si sigue disponible, lo compro por la app con envío."])
        return rng.choice([f"Hola otra vez! He visto que lo has bajado a {pedido} €. ¿Lo dejarías en {p} €? Te lo pago al momento por Wallapop.",
                           f"Buenas! Vi que bajaste el precio. Si te encaja {p} €, lo compro hoy por la app."])
    return None  # humano_mano / humano_pregunta: lo lleva Pau
