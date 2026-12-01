"""Atención a compradores en la base: responder(), procesar() y el envío de lo programado.

Modos (`ajustes.negociador_modo`, el mismo del negociador y de su canal de Wallapop):
- 'borrador': no sale nada; Pau ve los borradores en la app.
- 'aprobado': `enviar_pendientes()` envía SOLO lo que Pau aprobó (visto bueno, `aprobar_mensaje`) o escribió él.
- 'auto': envía también los borradores del bot a su hora, salvo en chats 'humano'/'cerrada'; la única
  excepción es la respuesta segura con la que el bot pasa el chat a Pau («lo miro y te digo», «todo por la
  app»), marcada `segura`, para que nadie se quede sin respuesta.
Ritmo humano: cada respuesta se programa a 2-20 min y solo sale de 9 a 22 h (hora de España), con el tope
`mensajes_hora` compartido con el negociador.
"""
import json
import logging
import random
from datetime import datetime, time, timedelta

from ..db import conn
from ..negociador import ritmo
from . import articulo, estrategia, ia, lector, redactor

log = logging.getLogger("segundea.atencion")

HORA_INICIO, HORA_FIN = 9, 22
RETRASO_MIN, RETRASO_MAX = 2, 20
AVISO_HUMANO_CADA_MIN = 30
TERMINADO_STOCK = ("vendido", "devuelto", "perdido")
ACCIONES_DINERO = ("contraofertar", "aceptar_oferta")


def _f(v):
    return float(v) if v is not None else None


def _iso(d: datetime) -> str:
    return d.astimezone(ritmo.ESPANA).isoformat(timespec="seconds")


# ───────────────────────── ritmo (9-22 h) ─────────────────────────
def es_horario(momento: datetime) -> bool:
    return HORA_INICIO <= momento.astimezone(ritmo.ESPANA).hour < HORA_FIN


def programar(desde: datetime | None = None, rng: random.Random | None = None) -> datetime:
    """Cuándo contestaría una persona: 2-20 min después; si cae fuera de 9-22 h, al día siguiente a las 9 y pico."""
    rng = rng or random.Random()
    m = (desde or ritmo.ahora()).astimezone(ritmo.ESPANA)
    m = m + timedelta(minutes=rng.randint(RETRASO_MIN, RETRASO_MAX), seconds=rng.randint(0, 59))
    if es_horario(m):
        return m
    dia = m.date() if m.hour < HORA_INICIO else m.date() + timedelta(days=1)
    return datetime.combine(dia, time(HORA_INICIO), ritmo.ESPANA) + timedelta(minutes=rng.randint(3, 50),
                                                                             seconds=rng.randint(0, 59))


# ───────────────────────── base ─────────────────────────
def _ajustes(c, *claves) -> dict:
    filas = c.execute("select clave, valor from ajustes where clave = any(%s)", (list(claves),)).fetchall()
    return {f["clave"]: f["valor"] for f in filas}


def _aviso(c, tipo: str, titulo: str, cuerpo: str, **datos) -> None:
    c.execute("insert into avisos(tipo, titulo, cuerpo, datos) values (%s,%s,%s,%s::jsonb)",
              (tipo, titulo, cuerpo, json.dumps(datos, default=str)))


def _conversacion(c, stock_id: int, plataforma: str, conversacion_id: str, comprador: str | None) -> dict:
    c.execute("""insert into conversaciones_venta (stock_id, plataforma, conversacion_id, comprador)
                 values (%s,%s,%s,%s) on conflict (plataforma, conversacion_id) do nothing""",
              (stock_id, plataforma, conversacion_id, comprador))
    return c.execute("select * from conversaciones_venta where plataforma=%s and conversacion_id=%s for update",
                     (plataforma, conversacion_id)).fetchone()


def _redactar(accion: str, ctx: dict, rng, usadas: set, historial: list[dict], borrador: str) -> str:
    if borrador and ia.disponible() and accion not in ("seguridad", "vendido", "ignorar"):
        mejor = ia.redactar(accion, ctx, historial, borrador)
        if mejor:
            return mejor
    return borrador


def _sale_solo(modo: str, estado_conv: str, m: dict) -> bool:
    """¿Puede salir este mensaje sin más visto bueno? (misma regla que los pendientes del canal del negociador)."""
    if m.get("de") == "pau" or m.get("aprobado"):
        return modo in ("aprobado", "auto")
    if modo != "auto" or m.get("de") != "bot":
        return False
    return estado_conv not in ("humano", "cerrada") or bool(m.get("segura"))


# ───────────────────────── decisión ─────────────────────────
def _decidir(lect: dict, art: dict, conv: dict, datos: dict, ctx: dict, rng, u: set) -> dict:
    """→ {"accion","texto","estado","precio","motivo","aviso":(tipo,titulo,cuerpo)|None, "cambios":{...}}"""
    it = lect["intencion"]
    publicado = art["publicado"]
    actual = _f(conv["precio_actual"])
    esc = datos.get("escalera") or []
    suelo = datos.get("suelo")
    estado = conv["estado"] if conv["estado"] not in ("cerrada",) else "abierta"
    titulo = art["titulo"]
    r = {"accion": "responder", "texto": None, "estado": estado, "precio": None, "motivo": None, "aviso": None,
         "cambios": {}}

    if it in ("insulto", "spam"):
        return {**r, "accion": "ignorar", "estado": "cerrada", "motivo": it, "cambios": {"marca": it}}
    if it == "seguridad":
        return {**r, "accion": "humano", "texto": redactor.redactar("seguridad", ctx, rng, u), "estado": "humano",
                "motivo": "Pide pago o contacto fuera de Wallapop / datos personales",
                "aviso": ("sistema", f"Posible estafa en tu venta: {titulo}",
                          "El comprador propone salir de Wallapop (pago, contacto o datos personales). "
                          "Le he contestado que todo por la app y lo dejo para ti.")}
    if art["estado_stock"] in TERMINADO_STOCK and conv["estado"] not in ("acordada", "vendida"):
        return {**r, "texto": redactor.redactar("vendido", ctx, rng, u), "estado": "cerrada", "motivo": "ya vendido"}

    previo = ""
    if lect.get("temas") and it in ("oferta", "acepta", "regateo"):
        previo, faltan, h = redactor.responder_temas(lect["temas"], art, ctx, rng, u)
        if h:
            r["cambios"]["humano_tema"] = faltan or ["fotos"]

    precio_d = None
    if it in ("oferta", "regateo") or (it == "acepta" and (lect.get("fuerte") or actual is not None)):
        if publicado is None:
            return {**r, "accion": "humano", "texto": redactor.redactar("no_sabe", ctx, rng, u), "estado": "humano",
                    "motivo": "Hablan de precio y el artículo no tiene precio publicado",
                    "aviso": ("sistema", f"Chat de venta sin precio: {titulo}",
                              "Un comprador habla de precio pero no consta el precio publicado.")}
        if conv["estado"] in ("acordada", "vendida") and conv["precio_acordado"] is not None and it != "oferta":
            precio_d = {"accion": "aceptar", "precio": float(conv["precio_acordado"]), "ridicula": False}
        elif it == "oferta":
            precio_d = estrategia.decidir_oferta(lect["cifra"], publicado, suelo, esc, actual)
        elif it == "regateo":
            precio_d = estrategia.decidir_regateo(publicado, suelo, esc, actual)
        else:
            precio_d = {"accion": "aceptar", "precio": lect.get("cifra") or actual or publicado, "ridicula": False}
            if float(precio_d["precio"]) < estrategia.suelo_redondeado(suelo) and float(precio_d["precio"]) < publicado:
                precio_d = estrategia.decidir_regateo(publicado, suelo, esc, actual)   # nunca bajo el suelo

    if precio_d:
        pctx = {**ctx, "precio": precio_d["precio"], "cifra": lect.get("cifra"), "ridicula": precio_d.get("ridicula"),
                "sin_margen": not esc}
        texto = redactor.redactar(precio_d["accion"], pctx, rng, u)
        texto = redactor._junta(previo, texto)
        if precio_d["accion"] == "aceptar":
            p = float(precio_d["precio"])
            ya = conv["estado"] in ("acordada", "vendida") and _f(conv["precio_acordado"]) == p
            return {**r, "accion": "aceptar_oferta", "texto": texto, "estado": "acordada" if conv["estado"] != "vendida" else "vendida",
                    "precio": p, "cambios": {**r["cambios"], "precio_acordado": p},
                    "aviso": None if ya else ("trato", f"Venta acordada: {titulo} por {redactor._e(p)} €",
                                              f"Un comprador acepta {redactor._e(p)} € (publicado {redactor._e(publicado)} €, "
                                              f"mínimo {redactor._e(estrategia.suelo_redondeado(suelo))} €). "
                                              "Acepta su oferta/compra en Wallapop.")}
        topes = datos.get("topes", 0) + (1 if precio_d["accion"] == "tope" else 0)
        return {**r, "accion": "contraofertar", "texto": texto, "estado": "oferta", "precio": precio_d["precio"],
                "cambios": {**r["cambios"], "precio_actual": precio_d["precio"], "topes": topes}}

    if it == "acepta":            # «vale», «ok» sin nada pendiente: acuse de recibo
        if lect.get("temas"):
            texto, faltan, h = redactor.responder_temas(lect["temas"], art, ctx, rng, u)
            return _con_humano(r, texto, faltan, h, titulo)
        return {**r, "texto": redactor.redactar("gracias", ctx, rng, u)}
    if it == "compra_hecha":
        return {**r, "texto": redactor.redactar("compra_hecha", ctx, rng, u),
                "estado": "acordada" if conv["estado"] != "vendida" else "vendida",
                "aviso": ("trato", f"Dice que ya ha comprado: {titulo}",
                          "El comprador dice que ya ha hecho la compra/oferta en Wallapop. Revísala y acéptala.")}
    if it == "rechaza":
        return {**r, "texto": redactor.redactar("rechaza", ctx, rng, u)}
    if it == "preguntas":
        texto, faltan, h = redactor.responder_temas(lect["temas"], art, ctx, rng, u)
        return _con_humano(r, texto, faltan, h, titulo)
    if it == "saludo":
        return {**r, "texto": redactor.redactar("saludo", ctx, rng, u)}
    if it == "gracias":
        return {**r, "texto": redactor.redactar("gracias", ctx, rng, u)}
    # no lo entendemos: respuesta neutra y a Pau
    return {**r, "accion": "humano", "texto": redactor.redactar("no_sabe", ctx, rng, u), "estado": "humano",
            "motivo": "El bot no sabe qué contestar",
            "aviso": ("sistema", f"Pregunta para ti en tu venta: {titulo}",
                      "Le he dicho «lo miro y te digo». Contéstale tú.")}


def _con_humano(r: dict, texto: str, faltan: list[str], humano: bool, titulo: str) -> dict:
    if not humano:
        return {**r, "texto": texto}
    que = ", ".join(faltan) if faltan else "fotos"
    return {**r, "accion": "humano", "texto": texto, "estado": "humano",
            "motivo": f"Pregunta que tiene que contestar Pau ({que})",
            "aviso": ("sistema", f"Pregunta para ti en tu venta: {titulo}",
                      f"El comprador pregunta por {que}. Le he contestado lo que sé y que lo miras.")}


# ───────────────────────── responder ─────────────────────────
def _respuesta(conv: dict, texto=None, accion="responder", precio=None, **extra) -> dict:
    d = {"texto": texto, "accion": accion, "estado": conv["estado"], "conversacion": conv["id"],
         "programado_para": extra.pop("programado_para", None), **extra}
    if precio is not None:
        d["precio"] = precio
    return d


def responder(stock_id: int, conversacion_id: str, texto_comprador: str, *, plataforma: str = "wallapop",
              comprador: str | None = None, id_mensaje: str | None = None, cola: bool = False) -> dict:
    """Mete el mensaje del comprador, decide y deja la respuesta programada (en borrador o aprobada según el modo).
    `cola=True`: `texto_comprador` es todo lo que el comprador escribió desde nuestro último mensaje (así lo da
    el canal en cada lectura); se descarta lo ya visto y solo se contesta lo nuevo.
    → {"texto","accion": "responder"|"aceptar_oferta"|"contraofertar"|"humano"|"ignorar", "precio"?,
       "estado","conversacion","programado_para","sale_solo"}"""
    texto_comprador = (texto_comprador or "").strip()
    with conn() as c:
        art = articulo.cargar(c, stock_id)
        if art is None:
            raise ValueError(f"no existe el stock {stock_id}")
        conv = _conversacion(c, stock_id, plataforma, str(conversacion_id), comprador)
        mensajes = list(conv["mensajes"] or [])
        datos = dict(conv["datos"] or {})
        ahora = ritmo.ahora()
        if not texto_comprador:
            return _respuesta(conv, None, "ignorar")
        if id_mensaje and any(m.get("id_mensaje") == id_mensaje for m in mensajes):
            return _respuesta(conv, None, "ignorar", duplicado=True)
        if cola:
            texto_comprador = solo_lo_nuevo(mensajes, texto_comprador)
            if not texto_comprador:
                return _respuesta(conv, None, "ignorar", duplicado=True)

        for m in mensajes:                      # borradores que ya no tocan (el comprador ha vuelto a escribir)
            if m["de"] == "bot" and not m.get("enviado") and not m.get("aprobado"):
                m["obsoleto"] = True
        entrada = {"de": "comprador", "texto": texto_comprador, "en": _iso(ahora)}
        if id_mensaje:
            entrada["id_mensaje"] = id_mensaje
        mensajes.append(entrada)

        def guardar(**campos):
            base = {"mensajes": json.dumps(mensajes, ensure_ascii=False), "datos": json.dumps(datos, default=str),
                    "comprador": comprador}
            base.update(campos)
            sets = ", ".join(f"{k} = %({k})s" for k in base if k != "comprador")
            c.execute(f"""update conversaciones_venta set {sets}, comprador = coalesce(%(comprador)s, comprador),
                          actualizada_en = now() where id = %(id)s""", {**base, "id": conv["id"]})

        # Lo lleva Pau o está marcada: el bot no contesta (Pau ya está avisado; recordatorio cada 30 min)
        if conv["estado"] == "humano":
            if lector.leer(texto_comprador)["intencion"] == "seguridad":
                # aunque lo lleve Pau: aviso siempre y respuesta segura (sale sola en 'auto')
                rng = random.Random(f"{conv['id']}:{len(mensajes)}")
                usadas = set(datos.get("usadas", []))
                segura = redactor.redactar("seguridad", {}, rng, usadas)
                datos["usadas"] = sorted(usadas)[-120:]
                previos = [datetime.fromisoformat(m["programado_para"]) for m in mensajes
                           if m["de"] == "bot" and m.get("programado_para") and not m.get("obsoleto")]
                cuando = programar(max([ahora] + previos), rng)
                nuevo = {"de": "bot", "texto": segura, "en": _iso(ahora), "enviado": False, "aprobado": False,
                         "programado_para": _iso(cuando), "accion": "humano", "precio": None,
                         "intencion": "seguridad", "segura": True}
                mensajes.append(nuevo)
                _aviso(c, "sistema", f"Posible estafa en tu venta: {art['titulo']}",
                       f"El comprador propone salir de Wallapop (pago, contacto o datos personales). "
                       f"Mensaje: «{texto_comprador[:300]}»", conversacion_venta_id=conv["id"], stock_id=stock_id,
                       motivo="posible_estafa")
                datos["ultimo_aviso"] = _iso(ahora)
                guardar(programado_para=cuando)
                return _respuesta(conv, segura, "humano", programado_para=_iso(cuando),
                                  sale_solo=_sale_solo(_ajustes(c, "negociador_modo").get("negociador_modo") or "borrador",
                                                       "humano", nuevo), intencion="seguridad")
            ult = datos.get("ultimo_aviso")
            if not ult or ahora - datetime.fromisoformat(ult) > timedelta(minutes=AVISO_HUMANO_CADA_MIN):
                _aviso(c, "sistema", f"Nuevo mensaje en tu venta: {art['titulo']}", texto_comprador[:300],
                       conversacion_venta_id=conv["id"], stock_id=stock_id, motivo="humano")
                datos["ultimo_aviso"] = _iso(ahora)
            guardar()
            return _respuesta(conv, None, "humano")
        if conv["estado"] == "cerrada" and datos.get("marca"):
            guardar()
            return _respuesta(conv, None, "ignorar")

        # Suelo y escalera (se recalculan por si Pau cambió el precio o los costes)
        aj = _ajustes(c, "negociador_modo", "zona")
        modo = aj.get("negociador_modo") or "borrador"
        suelo, origen = articulo.suelo(c, art)
        publicado = art["publicado"]
        esc = estrategia.escalera(publicado, suelo) if publicado else []
        actual = _f(conv["precio_actual"])
        if actual is not None and publicado is not None and (actual > publicado or datos.get("publicado") != publicado):
            actual = None if actual >= publicado else actual
        datos.update(suelo=suelo, suelo_origen=origen, publicado=publicado, escalera=esc)
        conv = {**conv, "precio_actual": actual}

        lect = lector.leer(texto_comprador, publicado, actual)
        if lect["intencion"] == "desconocido" and ia.disponible():
            l_ia = ia.interpretar(texto_comprador, {"titulo": art["titulo"], "publicado": publicado, "actual": actual})
            if l_ia:
                lect = {**lect, **l_ia}

        usadas = set(datos.get("usadas", []))
        rng = random.Random(f"{conv['id']}:{len(mensajes)}")
        ctx = {"zona": aj.get("zona") or {}, "titulo": art["titulo"], "precio_publicado": publicado}
        dec = _decidir(lect, art, conv, datos, ctx, rng, usadas)

        texto = dec["texto"]
        primera = not any(m["de"] in ("bot", "pau") for m in mensajes)
        if texto and primera and dec["accion"] not in ("ignorar", "humano") and lect["intencion"] != "saludo" \
                and rng.random() < 0.7:
            texto = redactor._junta(redactor.saludo(rng, usadas), texto)
        if texto:
            texto = _redactar(dec["accion"], {**ctx, "precio": dec["precio"], "cifra": lect.get("cifra")},
                              rng, usadas, mensajes, texto)
        datos["usadas"] = sorted(usadas)[-120:]
        for k in ("marca", "topes"):
            if k in dec["cambios"]:
                datos[k] = dec["cambios"][k]
        if dec["cambios"].get("humano_tema") and dec["estado"] != "humano":
            # oferta + pregunta que no sabemos (o fotos): el precio sigue su curso, pero Pau tiene que mirarlo
            que = ", ".join(dec["cambios"]["humano_tema"])
            aviso = ("sistema", f"Pregunta para ti en tu venta: {art['titulo']}",
                     f"Pregunta por {que}: le he dicho que lo miras.")
            if dec["accion"] in ACCIONES_DINERO:
                if dec["aviso"]:
                    tipo, tit, cuerpo = dec["aviso"]
                    dec = {**dec, "aviso": (tipo, tit, f"{cuerpo} Además pregunta por {que}: le he dicho que lo miras.")}
                else:
                    dec = {**dec, "aviso": aviso, "motivo": f"Pregunta por {que}"}
            else:
                dec = {**dec, "estado": "humano", "accion": "humano", "aviso": dec["aviso"] or aviso,
                       "motivo": f"Pregunta que tiene que contestar Pau ({que})"}

        cuando = None
        sale = False
        if texto:
            previos = [datetime.fromisoformat(m["programado_para"]) for m in mensajes
                       if m["de"] == "bot" and m.get("programado_para") and not m.get("obsoleto")]
            cuando = programar(max([ahora] + previos), rng)
            nuevo = {"de": "bot", "texto": texto, "en": _iso(ahora), "enviado": False, "aprobado": False,
                     "programado_para": _iso(cuando), "accion": dec["accion"], "precio": dec["precio"],
                     "intencion": lect["intencion"]}
            if dec["estado"] == "humano" and dec["accion"] == "humano":
                nuevo["segura"] = True          # neutra o de seguridad: puede salir aunque lo lleve Pau
            mensajes.append(nuevo)
            sale = _sale_solo(modo, dec["estado"], nuevo)
        if dec["aviso"]:
            tipo, titulo, cuerpo = dec["aviso"]
            _aviso(c, tipo, titulo, f"{cuerpo} Mensaje: «{texto_comprador[:300]}»", conversacion_venta_id=conv["id"],
                   stock_id=stock_id, precio=dec["precio"], motivo=dec["motivo"] or dec["accion"])
            datos["ultimo_aviso"] = _iso(ahora)

        precio_actual = dec["cambios"].get("precio_actual", actual)
        guardar(estado=dec["estado"], precio_actual=precio_actual,
                precio_ofrecido=lect.get("cifra") if lect.get("cifra") is not None else conv["precio_ofrecido"],
                precio_acordado=dec["cambios"].get("precio_acordado", conv["precio_acordado"]),
                motivo_humano=dec["motivo"] if dec["estado"] == "humano" else None,
                programado_para=cuando)
        conv = {**conv, "estado": dec["estado"]}
        return _respuesta(conv, texto, dec["accion"], dec["precio"], programado_para=_iso(cuando) if cuando else None,
                          sale_solo=sale, intencion=lect["intencion"])


# ───────────────────────── procesar (lo que llega del canal) ─────────────────────────
def _lineas(texto: str) -> list[str]:
    return [x.strip() for x in (texto or "").split("\n") if x.strip()]


def solo_lo_nuevo(mensajes: list[dict], texto_cola: str) -> str:
    """El canal pasa todo lo que escribió el comprador desde nuestro último mensaje ENVIADO. Quita lo que ya
    teníamos guardado de esa tanda (aunque aún no hayamos contestado) y devuelve solo lo nuevo."""
    vistos: list[str] = []
    for m in mensajes:
        if m.get("de") in ("bot", "pau") and m.get("enviado"):
            vistos = []
        elif m.get("de") == "comprador":
            vistos += _lineas(m.get("texto"))
    lineas = _lineas(texto_cola)
    if lineas[:len(vistos)] == vistos:
        nuevas = lineas[len(vistos):]
    else:
        ya = set(vistos)
        nuevas = [x for x in lineas if x not in ya]
    return "\n".join(nuevas)


def stock_de_anuncio(c, anuncio_id: str) -> int | None:
    """Nuestro stock publicado con ese anuncio ('wallapop:<item_id>' o el item_id pelado), o None."""
    plataforma, _, item = (anuncio_id or "").partition(":")
    if not item:
        plataforma, item = "wallapop", plataforma
    if not item:
        return None
    r = c.execute("""select s.id from stock s, jsonb_array_elements(s.plataformas) p
                     where p->>'item_id' = %s and coalesce(p->>'plataforma', 'wallapop') = %s
                     order by (s.estado = 'publicado') desc, s.id desc limit 1""", (item, plataforma)).fetchone()
    return r["id"] if r else None


def procesar(mensajes: list[dict]) -> dict:
    """Recibe los chats de NUESTROS anuncios que pasa `canal_wallapop.leer_respuestas()`:
    [{"stock_id","conversacion_id","item_id","url_chat","texto" (lo último del comprador), "mensajes", "tipo"}].
    También admite el formato corto {"anuncio_id","texto","id_mensaje","conversacion_id"?,"comprador"?}.
    Lo ya visto se descarta; lo que no es nuestro se devuelve en "no_nuestros"."""
    res = {"respondidos": 0, "humano": 0, "ignorados": 0, "errores": 0, "no_nuestros": [], "respuestas": []}
    grupos: dict[tuple, dict] = {}
    with conn() as c:
        for m in mensajes or []:
            sid = m.get("stock_id") or stock_de_anuncio(c, m.get("anuncio_id") or m.get("item_id"))
            if sid is None:
                res["no_nuestros"].append(m)
                continue
            plataforma = m.get("plataforma") or ((m.get("anuncio_id") or "").partition(":")[0] if ":" in (m.get("anuncio_id") or "") else "wallapop")
            conv_id = m.get("conversacion_id") or m.get("url_chat") or \
                f"{m.get('anuncio_id') or m.get('item_id') or sid}:{m.get('comprador') or 'comprador'}"
            g = grupos.setdefault((plataforma, str(conv_id)), {"stock_id": int(sid), "textos": [], "ids": [],
                                                               "comprador": m.get("comprador")})
            if m.get("texto"):
                g["textos"].append(str(m["texto"]).strip())
            if m.get("id_mensaje"):
                g["ids"].append(str(m["id_mensaje"]))
    for (plataforma, conv_id), g in grupos.items():
        try:
            r = responder(g["stock_id"], conv_id, "\n".join(t for t in g["textos"] if t), plataforma=plataforma,
                          comprador=g["comprador"], id_mensaje="+".join(g["ids"]) or None, cola=not g["ids"])
        except Exception:  # noqa: BLE001 — un chat roto no para a los demás
            log.exception("no se pudo contestar el chat %s", conv_id)
            res["errores"] += 1
            continue
        res["respuestas"].append({"conversacion_id": conv_id, **r})
        if r["accion"] == "ignorar":
            res["ignorados"] += 1
        elif r["accion"] == "humano" or r["estado"] == "humano":
            res["humano"] += 1
        if r.get("texto"):
            res["respondidos"] += 1
    return res


# ───────────────────────── envío ─────────────────────────
def pendientes(modo: str, ahora: datetime | None = None) -> list[dict]:
    """Lo que tocaría enviar ya según el modo, de uno en uno por chat y en orden:
    [{"id","idx","conversacion_id","plataforma","texto"}]."""
    if modo not in ("aprobado", "auto"):
        return []
    ahora = ahora or ritmo.ahora()
    if not es_horario(ahora):
        return []
    out = []
    with conn() as c:
        convs = c.execute("""select id, plataforma, conversacion_id, estado, mensajes from conversaciones_venta
                              where not (estado = 'cerrada' and datos ? 'marca') order by actualizada_en""").fetchall()
    for cv in convs:
        for i, m in enumerate(cv["mensajes"] or []):
            if m.get("enviado") or m.get("obsoleto") or m.get("de") not in ("bot", "pau"):
                continue
            prog = m.get("programado_para")
            if m["de"] == "bot" and prog and datetime.fromisoformat(prog) > ahora:
                break                          # el siguiente de este chat aún no toca
            if _sale_solo(modo, cv["estado"], m):
                out.append({"id": cv["id"], "idx": i, "conversacion_id": cv["conversacion_id"],
                            "plataforma": cv["plataforma"], "texto": m["texto"]})
            break
    return out


def enviados_ultima_hora() -> int:
    with conn() as c:
        return c.execute("""select count(*) n from conversaciones_venta cv, jsonb_array_elements(cv.mensajes) m
                            where m->>'canal' = 'wallapop'
                              and (m->>'enviado_en')::timestamptz > %s""",
                         (ritmo.ahora() - timedelta(hours=1),)).fetchone()["n"]


def _marcar_enviado(conv_id: int, idx: int, extra: dict | None = None) -> None:
    with conn() as c:
        c.execute("""update conversaciones_venta set mensajes = jsonb_set(mensajes, %s::text[],
                       (mensajes -> %s::int) || jsonb_build_object('enviado', true, 'enviado_en', %s::text,
                                                                   'canal', 'wallapop', 'url_chat', %s::text)),
                     programado_para = null, actualizada_en = now() where id = %s""",
                  ([str(idx)], idx, _iso(ritmo.ahora()), (extra or {}).get("url_chat"), conv_id))


def enviar_pendientes(nav=None, maximo: int = 3) -> dict:
    """Envía por `canal_wallapop.enviar(None, texto, conversacion_id=...)` lo que toca según el modo, en horario
    9-22 h y sin pasar de `mensajes_hora` (contando también los del negociador). Se para al primer freno."""
    from ..db import ajuste
    from ..negociador import canal_wallapop as canal
    r = {"enviados": 0, "parado": None}
    modo = ajuste("negociador_modo", "borrador") or "borrador"
    if modo not in ("aprobado", "auto"):
        r["parado"] = "modo borrador"
        return r
    if not es_horario(ritmo.ahora()):
        r["parado"] = "fuera de horario"
        return r
    frenos = tuple(x for x in (getattr(canal, n, None) for n in ("FueraDeTopes", "CanalFrenado", "NoEnviado"))
                   if isinstance(x, type))
    tope = int(ajuste("mensajes_hora", 20) or 20)
    for p in pendientes(modo)[:maximo]:
        ya = enviados_ultima_hora()
        if hasattr(canal, "enviados_ultima_hora"):
            ya += canal.enviados_ultima_hora()
        if ya >= tope:
            r["parado"] = "tope de mensajes por hora"
            break
        try:
            kw = {"conversacion_id": p["conversacion_id"]}
            if nav is not None:
                kw["nav"] = nav
            res = canal.enviar(None, p["texto"], **kw)
        except NotImplementedError:
            r["parado"] = "canal sin implementar"
            break
        except frenos as e:  # type: ignore[misc]
            r["parado"] = f"{type(e).__name__}: {e}"
            break
        _marcar_enviado(p["id"], p["idx"], res if isinstance(res, dict) else None)
        r["enviados"] += 1
    return r
