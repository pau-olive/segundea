"""Negociaciones en la base: preparar, siguiente_mensaje y las revisiones del bucle.

Modo `borrador` (el único activo): todo mensaje del bot se guarda con `enviado=false` y un
`programado_para` de hora humana; Pau lo aprueba desde la app (la API lo marca como enviado).
"""
import json
import logging
import random
from datetime import datetime, timedelta

from ..db import conn
from . import estrategia, ia, lector, preguntas, redactor, ritmo

log = logging.getLogger("segundea.negociador")

ACTIVAS = ("preparada", "preguntando", "ofertado", "contraoferta")
HORAS_RECORDATORIO = 24      # sin respuesta tras enviar → un recordatorio
HORAS_ABANDONO = 48          # y si sigue sin contestar tras el recordatorio → perdida
MAX_REAPERTURAS = 2


def _f(v):
    return float(v) if v is not None else None


def _iso(d: datetime) -> str:
    return d.astimezone(ritmo.ESPANA).isoformat(timespec="seconds")


def _ajustes(c, *claves) -> dict:
    filas = c.execute("select clave, valor from ajustes where clave = any(%s)", (list(claves),)).fetchall()
    return {f["clave"]: f["valor"] for f in filas}


def _aviso(c, tipo: str, titulo: str, cuerpo: str, **datos) -> None:
    c.execute("insert into avisos(tipo, titulo, cuerpo, datos) values (%s,%s,%s,%s::jsonb)",
              (tipo, titulo, cuerpo, json.dumps(datos, default=str)))


def _anuncio(c, anuncio_id: str) -> dict | None:
    return c.execute("""
        select a.id, a.titulo, a.precio, a.nicho, a.envio, a.estado, a.extras, a.problemas, a.url,
               f.nombre as ficha_nombre,
               o.apertura, o.maximo, o.precio_venta, o.estado as op_estado
          from anuncios a
          left join fichas f on f.id = a.ficha_id
          left join oportunidades o on o.anuncio_id = a.id
         where a.id = %s""", (anuncio_id,)).fetchone()


def _mensaje_bot(texto: str, accion: str, precio=None, momento: datetime | None = None) -> dict:
    ahora = ritmo.ahora()
    return {"de": "bot", "texto": texto, "en": _iso(ahora), "enviado": False,
            "programado_para": _iso(momento or ritmo.programar(ahora)), "accion": accion,
            "precio": precio}


def _redactar(accion: str, ctx: dict, rng, datos: dict, historial: list[dict]) -> str | None:
    usadas = set(datos.get("usadas", []))
    texto = redactor.redactar(accion, ctx, rng, usadas)
    datos["usadas"] = sorted(usadas)[-80:]
    if texto and ia.disponible():
        mejor = ia.redactar(accion, ctx, historial, texto)
        if mejor:
            return mejor
    return texto


# ───────────────────────── preparar ─────────────────────────
def preparar(anuncio_id: str) -> int:
    """Crea la negociación ('preparada') con apertura/máximo y el 1.er mensaje en borrador.
    Si ya hay una activa para ese anuncio, devuelve su id."""
    with conn() as c:
        ya = c.execute("""select id from negociaciones where anuncio_id=%s and estado = any(%s)
                          order by id desc limit 1""", (anuncio_id, list(ACTIVAS) + ["humano"])).fetchone()
        if ya:
            return ya["id"]
        a = _anuncio(c, anuncio_id)
        if a is None:
            raise ValueError(f"no existe el anuncio {anuncio_id}")
        if a["apertura"] is None or a["maximo"] is None:
            # la apertura/máximo los calcula segundea.oportunidades (márgenes por nicho y rent_objetivo):
            # si aún no está puntuado se puntúa ahora; solo si no es candidata se usan los de respaldo de limites()
            try:
                from ..oportunidades import puntuar
                if puntuar(anuncio_id):
                    a = _anuncio(c, anuncio_id)
            except Exception as e:  # noqa: BLE001
                log.warning("preparar(%s): no se pudo puntuar: %s", anuncio_id, e)
        aj = _ajustes(c, "tope_articulo", "chats_nuevos_dia", "negociador_modo")
        pedido = float(a["precio"])
        apertura, maximo = estrategia.limites(_f(a["apertura"]), _f(a["maximo"]), pedido, _f(aj.get("tope_articulo")))
        esc = estrategia.escalera(apertura, maximo)
        titulo = a["ficha_nombre"] or a["titulo"]
        pids = preguntas.elegir(a["nicho"], a["titulo"], a["extras"], a["problemas"])

        # Ritmo y tope de chats nuevos por día
        rng = random.Random(f"{anuncio_id}:0")
        cuando = ritmo.programar(rng=rng)
        tope = int(aj.get("chats_nuevos_dia") or 15)
        for _ in range(30):
            n = c.execute("select count(*) as n from negociaciones where dia_inicio=%s",
                          (ritmo.dia(cuando),)).fetchone()["n"]
            if n < tope:
                break
            manana = datetime.combine(ritmo.dia(cuando) + timedelta(days=1), datetime.min.time(), ritmo.ESPANA)
            cuando = ritmo.siguiente_hueco(manana, rng)

        datos = {"escalera": esc, "paso": -1, "maximo_original": maximo, "preguntas": pids, "problemas": [],
                 "precio_mercado": _f(a["precio_venta"]), "pedido_inicial": pedido, "titulo": titulo,
                 "recordatorios": 0, "reaperturas": 0, "usadas": []}
        ctx = {"nicho": a["nicho"], "preguntas": pids, "envio": a["envio"] is not False}
        texto = _redactar("saludo_preguntas", ctx, rng, datos, [])
        msj = _mensaje_bot(texto, "saludo_preguntas", None, cuando)
        modo = aj.get("negociador_modo") or "borrador"
        r = c.execute("""
            insert into negociaciones (anuncio_id, estado, modo, apertura, maximo, mensajes, fase, datos,
                                       programado_para, dia_inicio)
            values (%s, 'preparada', %s, %s, %s, %s::jsonb, 'preguntas', %s::jsonb, %s, %s) returning id""",
            (anuncio_id, "auto" if modo == "auto" else "borrador", apertura, maximo, json.dumps([msj]),
             json.dumps(datos), cuando, ritmo.dia(cuando))).fetchone()
        return r["id"]


# ───────────────────────── siguiente_mensaje ─────────────────────────
def _respuesta(neg: dict, texto=None, precio=None) -> dict:
    return {"texto": texto, "estado": neg["estado"], "precio": precio if precio is not None else _f(neg["precio_actual"]),
            "pasar_a_humano": neg["estado"] == "humano", "motivo": neg.get("motivo_humano"),
            "programado_para": neg.get("programado_para")}


def siguiente_mensaje(negociacion_id: int, texto_vendedor: str | None = None) -> dict:
    """Mete la respuesta del vendedor (si la hay), decide y deja el siguiente mensaje en borrador.
    → {"texto","estado","precio","pasar_a_humano"} (+ "motivo","programado_para")."""
    with conn() as c:
        neg = c.execute("select * from negociaciones where id=%s for update", (negociacion_id,)).fetchone()
        if neg is None:
            raise ValueError(f"no existe la negociación {negociacion_id}")
        mensajes = list(neg["mensajes"] or [])
        datos = dict(neg["datos"] or {})
        ahora = ritmo.ahora()

        if not texto_vendedor or not texto_vendedor.strip():
            pend = next((m for m in reversed(mensajes) if m["de"] == "bot" and not m.get("enviado")
                         and not m.get("obsoleto")), None)
            return _respuesta(neg, pend["texto"] if pend else None)

        for m in mensajes:                      # borradores que ya no tocan
            if m["de"] == "bot" and not m.get("enviado"):
                m["obsoleto"] = True
        mensajes.append({"de": "vendedor", "texto": texto_vendedor.strip(), "en": _iso(ahora)})

        if neg["estado"] in ("cerrada", "cancelada", "humano"):
            c.execute("update negociaciones set mensajes=%s::jsonb, actualizada_en=now() where id=%s",
                      (json.dumps(mensajes), negociacion_id))
            return _respuesta(neg)

        a = _anuncio(c, neg["anuncio_id"])
        pedido = float(a["precio"])
        fase = neg["fase"] or "preguntas"
        if neg["estado"] == "perdida":          # vuelve a escribir tras la despedida
            fase = "final"
            datos["tope_dicho"] = True
        oferta = _f(neg["precio_actual"])

        lectura = lector.leer(texto_vendedor, pedido, oferta)
        if ia.disponible() and lectura["intencion"] not in ("pago_fuera", "en_mano", "vendido"):
            l_ia = ia.interpretar(texto_vendedor, {"titulo": datos.get("titulo"), "pedido": pedido, "oferta": oferta,
                                                   "fase": fase, "preguntas": datos.get("preguntas")})
            if l_ia:
                lectura = {**lectura, **{k: l_ia[k] for k in ("intencion", "cifra", "pregunta", "senales")}}
        else:
            l_ia = None

        evaluacion = None
        if fase == "preguntas":
            evaluacion = preguntas.evaluar(texto_vendedor, datos.get("preguntas") or [])
            if l_ia:
                ya = {p["id"] for p in evaluacion["problemas"]}
                for p in l_ia.get("problemas", []):
                    if p["id"] not in ya:
                        evaluacion["problemas"].append({"id": p["id"], "efecto": "descartar" if p["grave"] else "bajar",
                                                        "pct": 0 if p["grave"] else 0.08, "motivo": p["motivo"][:80]})
                resp = set(evaluacion["respondidas"]) | set(l_ia.get("respondidas", []))
                evaluacion["criticas_sin_responder"] = [i for i in evaluacion["criticas_sin_responder"] if i not in resp]

        ctx = {"fase": fase, "estado": neg["estado"], "pedido": pedido, "maximo": float(neg["maximo"]),
               "escalera": datos.get("escalera"), "paso": datos.get("paso", -1), "oferta": oferta,
               "tope_dicho": datos.get("tope_dicho", False), "repreguntado": datos.get("repreguntado", False)}
        dec = estrategia.decidir(ctx, lectura, evaluacion)
        datos.update(dec["cambios"])
        if evaluacion:
            datos["problemas"] = datos.get("problemas", []) + evaluacion["problemas"]
        maximo = float(dec["cambios"].get("maximo", neg["maximo"]))

        rng = random.Random(f"{negociacion_id}:{len(mensajes)}")
        mercado = datos.get("precio_mercado")
        mercado = mercado if mercado and mercado < pedido * 0.92 else None   # solo si apoya la oferta (y es cierto)
        rctx = {"precio": dec["precio"], "precio_mercado": mercado, "nicho": a["nicho"],
                "preguntas": datos.get("preguntas") or [], "problemas": datos.get("problemas", []),
                "pregunta": lectura.get("pregunta"), "pedido": pedido, "titulo": datos.get("titulo")}
        texto = _redactar(dec["accion"], rctx, rng, datos, mensajes)

        estado = dec["estado"]
        precio_actual = oferta
        if dec["accion"] in ("oferta", "subida", "tope") and dec["precio"] is not None:
            precio_actual = dec["precio"]
        precio_acordado = dec["precio"] if estado == "cerrada" else None
        motivo_humano = dec["motivo"] if estado == "humano" else None
        if estado == "perdida":
            datos["perdida_en"] = _iso(ahora)
            datos["precio_al_perder"] = pedido
            datos["motivo_perdida"] = dec["motivo"]
            datos["reintentable"] = dec["accion"] == "despedida"   # solo por precio; ni estado malo ni vendido

        cuando = None
        if texto:
            # nunca antes de que «salga» el mensaje anterior nuestro
            previos = [datetime.fromisoformat(m["programado_para"]) for m in mensajes
                       if m["de"] == "bot" and m.get("programado_para")]
            cuando = ritmo.programar(max([ahora] + previos), rng)
            mensajes.append(_mensaje_bot(texto, dec["accion"], dec["precio"], cuando))

        c.execute("""update negociaciones set estado=%s, fase=%s, maximo=%s, precio_actual=%s,
                         precio_acordado=coalesce(%s, precio_acordado), motivo_humano=%s, mensajes=%s::jsonb,
                         datos=%s::jsonb, programado_para=%s, actualizada_en=now() where id=%s""",
                  (estado, dec["fase"], maximo, precio_actual, precio_acordado, motivo_humano,
                   json.dumps(mensajes), json.dumps(datos, default=str), cuando, negociacion_id))

        titulo = datos.get("titulo") or a["titulo"]
        if estado == "cerrada":
            _aviso(c, "trato", f"Trato: {titulo} por {estrategia_e(precio_acordado)} €",
                   f"El vendedor acepta {estrategia_e(precio_acordado)} € (pedía {estrategia_e(pedido)} €, "
                   f"máximo {estrategia_e(maximo)} €). Falta tu visto bueno para comprar.",
                   negociacion_id=negociacion_id, anuncio_id=a["id"], precio=precio_acordado, url=a["url"],
                   acciones=["comprar", "cancelar"])
        elif estado == "humano":
            estafa = dec["accion"] == "humano_estafa"
            _aviso(c, "sistema", ("Posible estafa: " if estafa else "Negociación para ti: ") + titulo,
                   f"{dec['motivo']}. Mensaje del vendedor: «{texto_vendedor.strip()[:300]}»",
                   negociacion_id=negociacion_id, anuncio_id=a["id"], motivo="posible_estafa" if estafa else "humano")

        neg.update(estado=estado, precio_actual=precio_actual, motivo_humano=motivo_humano,
                   programado_para=_iso(cuando) if cuando else None)
        return _respuesta(neg, texto, dec["precio"])


def estrategia_e(v) -> str:
    return redactor._e(v) if v is not None else "?"


# ───────────────────────── revisiones del bucle ─────────────────────────
def crear_pendientes(limite: int = 20) -> int:
    """Oportunidades en 'negociando' sin negociación → preparar()."""
    with conn() as c:
        filas = c.execute("""select o.anuncio_id from oportunidades o
                              where o.estado='negociando'
                                and not exists (select 1 from negociaciones n where n.anuncio_id=o.anuncio_id)
                              order by o.nota desc limit %s""", (limite,)).fetchall()
    n = 0
    for f in filas:
        try:
            preparar(f["anuncio_id"])
            n += 1
        except Exception:
            log.exception("no se pudo preparar %s", f["anuncio_id"])
    return n


def _ultimo_envio(m: dict) -> datetime | None:
    v = m.get("enviado_en") or m.get("en")
    try:
        return datetime.fromisoformat(v) if v else None
    except ValueError:
        return None


def revisar_sin_respuesta(ahora: datetime | None = None) -> int:
    """Vendedor que no contesta: un recordatorio a las 24 h; si sigue sin contestar 48 h después, perdida."""
    ahora = ahora or ritmo.ahora()
    cambios = 0
    with conn() as c:
        negs = c.execute("select * from negociaciones where estado = any(%s) for update skip locked",
                         (list(ACTIVAS),)).fetchall()
        for neg in negs:
            mensajes = list(neg["mensajes"] or [])
            if not mensajes or mensajes[-1]["de"] != "bot" or not mensajes[-1].get("enviado"):
                continue                       # le toca al vendedor solo si lo último es nuestro y ya salió
            enviado = _ultimo_envio(mensajes[-1])
            if enviado is None:
                continue
            horas = (ahora - enviado).total_seconds() / 3600
            datos = dict(neg["datos"] or {})
            if datos.get("recordatorios", 0) == 0 and horas >= HORAS_RECORDATORIO:
                rng = random.Random(f"{neg['id']}:{len(mensajes)}")
                texto = redactor.redactar("recordatorio", {"precio": _f(neg["precio_actual"])}, rng)
                mensajes.append(_mensaje_bot(texto, "recordatorio", _f(neg["precio_actual"]), ritmo.programar(ahora, rng)))
                datos["recordatorios"] = 1
                c.execute("update negociaciones set mensajes=%s::jsonb, datos=%s::jsonb, programado_para=%s, "
                          "actualizada_en=now() where id=%s",
                          (json.dumps(mensajes), json.dumps(datos), mensajes[-1]["programado_para"], neg["id"]))
                cambios += 1
            elif datos.get("recordatorios", 0) >= 1 and mensajes[-1].get("accion") == "recordatorio" \
                    and horas >= HORAS_ABANDONO:
                a = c.execute("select precio from anuncios where id=%s", (neg["anuncio_id"],)).fetchone()
                datos.update(perdida_en=_iso(ahora), precio_al_perder=_f(a["precio"]),
                             motivo_perdida="sin respuesta", reintentable=True)
                c.execute("update negociaciones set estado='perdida', fase='fin', datos=%s::jsonb, "
                          "actualizada_en=now() where id=%s", (json.dumps(datos), neg["id"]))
                cambios += 1
    return cambios


def revisar_anuncios() -> int:
    """Negociaciones vivas cuyo anuncio ya se vendió o desapareció → perdida (sin mensaje)."""
    with conn() as c:
        r = c.execute("""update negociaciones n set estado='perdida', fase='fin', actualizada_en=now(),
                                datos = n.datos || jsonb_build_object('motivo_perdida','anuncio '||a.estado,
                                                                      'perdida_en', now(), 'reintentable', false)
                           from anuncios a
                          where a.id=n.anuncio_id and n.estado = any(%s) and a.estado in ('vendido','desaparecido')""",
                      (list(ACTIVAS),))
        return r.rowcount


def revisar_bajadas() -> int:
    """Perdidas por precio: si el anuncio baja (historial 'precio') y ahora nos encaja, se reabre."""
    n = 0
    with conn() as c:
        negs = c.execute("""select n.*, a.precio as precio_anuncio, a.estado as estado_anuncio
                              from negociaciones n join anuncios a on a.id=n.anuncio_id
                             where n.estado='perdida' and (n.datos->>'reintentable')::boolean is true
                               and coalesce((n.datos->>'reaperturas')::int, 0) < %s
                             for update of n skip locked""", (MAX_REAPERTURAS,)).fetchall()
        for neg in negs:
            datos = dict(neg["datos"])
            if neg["estado_anuncio"] != "activo" or not datos.get("perdida_en"):
                continue
            h = c.execute("""select despues from historial where anuncio_id=%s and tipo='precio' and en > %s
                             order by en desc limit 1""", (neg["anuncio_id"], datos["perdida_en"])).fetchone()
            if not h:
                continue
            despues = h["despues"]
            nuevo = _f(despues.get("precio") if isinstance(despues, dict) else despues) or _f(neg["precio_anuncio"])
            antes = _f(datos.get("precio_al_perder")) or _f(neg["precio_anuncio"])
            if nuevo is None or nuevo >= antes:
                continue
            maximo = float(neg["maximo"])
            if nuevo <= maximo:
                precio = nuevo
            elif nuevo <= maximo * 1.15:
                precio = estrategia.redondear(maximo)
            else:
                datos["precio_al_perder"] = nuevo      # aún lejos: esperamos a la siguiente bajada
                c.execute("update negociaciones set datos=%s::jsonb where id=%s", (json.dumps(datos), neg["id"]))
                continue
            mensajes = list(neg["mensajes"] or [])
            rng = random.Random(f"{neg['id']}:{len(mensajes)}")
            texto = redactor.redactar("rebaja_vista", {"precio": precio, "pedido": nuevo}, rng)
            mensajes.append(_mensaje_bot(texto, "rebaja_vista", precio, ritmo.programar(rng=rng)))
            datos.update(reaperturas=datos.get("reaperturas", 0) + 1, tope_dicho=True,
                         paso=len(datos.get("escalera") or []) - 1, recordatorios=0, reintentable=False)
            c.execute("""update negociaciones set estado='ofertado', fase='final', precio_actual=%s, mensajes=%s::jsonb,
                             datos=%s::jsonb, programado_para=%s, actualizada_en=now() where id=%s""",
                      (precio, json.dumps(mensajes), json.dumps(datos), mensajes[-1]["programado_para"], neg["id"]))
            n += 1
    return n
