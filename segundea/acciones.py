"""Acciones de Pau sobre una oportunidad (las usan la API, los botones de Telegram/ntfy y el asistente).

aplicar_accion(anuncio_id, accion, precio=None, origen="web") -> dict
  comprar          → oportunidad 'aprobada' + fila en stock ('en_camino', pagado = precio, o lo acordado en la
                     negociación, o lo pedido) + envío de entrada ('pendiente') en `envios`
  negociar         → 'negociando' + segundea.negociador.preparar()
  ofertar          → igual, fijando la apertura a `precio`
  descartar        → 'descartada' (y cancela la negociación abierta, si la hay)
  vista            → 'nueva' pasa a 'vista'
Nunca compra de verdad ni escribe a nadie: solo deja constancia. Respeta tope_articulo y gasto_max_dia.
Errores de negocio → {"ok": False, "error": "texto en español"} (la API lo traduce a 4xx).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from .db import conn

log = logging.getLogger("segundea.acciones")

ACCIONES = ("comprar", "negociar", "ofertar", "descartar", "vista")
NEGOCIACION_ABIERTA = ("preparada", "preguntando", "ofertado", "contraoferta", "humano")


def _error(texto: str, **extra) -> dict:
    return {"ok": False, "error": texto, **extra}


def _ajuste(c, clave, defecto):
    r = c.execute("select valor from ajustes where clave=%s", (clave,)).fetchone()
    return r["valor"] if r else defecto


def _anotar(c, anuncio_id: str, accion: str, precio, origen: str) -> None:
    """Rastro de acciones dentro del desglose (quién, cuándo, desde dónde)."""
    nota = {"accion": accion, "precio": precio, "origen": origen, "en": datetime.now(timezone.utc).isoformat()}
    c.execute("""update oportunidades set desglose = jsonb_set(desglose, '{acciones}',
                   coalesce(desglose->'acciones','[]'::jsonb) || %s::jsonb) where anuncio_id=%s""",
              (json.dumps([nota]), anuncio_id))


def _gastado_hoy(c) -> float:
    r = c.execute("""select coalesce(sum(precio_compra + coste_envio + coste_arreglo), 0) s from stock
                     where (comprado_en at time zone 'Europe/Madrid')::date
                           = (now() at time zone 'Europe/Madrid')::date
                       and estado not in ('devuelto')""").fetchone()
    return float(r["s"])


def aplicar_accion(anuncio_id: str, accion: str, precio: float | None = None, origen: str = "web") -> dict:
    if accion not in ACCIONES:
        return _error(f"acción desconocida: {accion}")
    if precio is not None:
        try:
            precio = float(precio)
        except (TypeError, ValueError):
            return _error("el precio no es un número")
        if precio <= 0:
            return _error("el precio tiene que ser mayor que 0")

    with conn() as c:
        a = c.execute("select * from anuncios where id=%s", (anuncio_id,)).fetchone()
        if not a:
            return _error("no existe ese anuncio")
        o = c.execute("select * from oportunidades where anuncio_id=%s", (anuncio_id,)).fetchone()

    if o is None and accion in ("comprar", "negociar", "ofertar"):
        # anuncio que aún no está puntuado (p.ej. desde el asistente): se intenta puntuar ahora
        from .oportunidades import puntuar
        puntuar(anuncio_id)
        with conn() as c:
            o = c.execute("select * from oportunidades where anuncio_id=%s", (anuncio_id,)).fetchone()
        if o is None:
            return _error("ese anuncio no es una oportunidad (no pasa los mínimos o falta precio de mercado)")
    if o is None:
        return _error("ese anuncio no tiene oportunidad")

    if accion == "vista":
        return _vista(anuncio_id, o, origen)
    if accion == "descartar":
        return _descartar(anuncio_id, o, origen)
    if accion == "comprar":
        return _comprar(a, o, precio, origen)
    return _negociar(a, o, accion, precio, origen)


def _vista(anuncio_id, o, origen):
    with conn() as c:
        if o["estado"] == "nueva":
            c.execute("update oportunidades set estado='vista' where anuncio_id=%s", (anuncio_id,))
            _anotar(c, anuncio_id, "vista", None, origen)
            estado = "vista"
        else:
            estado = o["estado"]
    return {"ok": True, "estado": estado, "negociacion_id": None, "stock_id": None}


def _descartar(anuncio_id, o, origen):
    if o["estado"] in ("aprobada", "comprada"):
        return _error("ya está aprobada/comprada: cámbialo desde el stock", estado=o["estado"])
    with conn() as c:
        c.execute("update oportunidades set estado='descartada' where anuncio_id=%s", (anuncio_id,))
        c.execute("""update negociaciones set estado='cancelada', actualizada_en=now()
                     where anuncio_id=%s and estado = any(%s)""", (anuncio_id, list(NEGOCIACION_ABIERTA)))
        _anotar(c, anuncio_id, "descartar", None, origen)
    return {"ok": True, "estado": "descartada", "negociacion_id": None, "stock_id": None}


def _precio_acordado(c, anuncio_id: str) -> float | None:
    r = c.execute("""select precio_acordado from negociaciones where anuncio_id=%s and precio_acordado is not null
                     and estado <> 'cancelada' order by actualizada_en desc, id desc limit 1""", (anuncio_id,)).fetchone()
    return float(r["precio_acordado"]) if r else None


def _crear_envio_entrada(c, stock_id: int, coste: float) -> int | None:
    """Envío de entrada de la compra. En su propio savepoint: si la base aún no tiene la tabla `envios`
    (migración 110 sin aplicar) la compra sigue adelante igual."""
    import psycopg
    try:
        with c.transaction():
            r = c.execute("""insert into envios (stock_id, sentido, estado, coste, transportista)
                             values (%s, 'entrada', 'pendiente', %s, %s) returning id""",
                          (stock_id, coste, None if coste > 0 else "en mano")).fetchone()
            return r["id"]
    except psycopg.errors.UndefinedTable:
        log.warning("sin tabla envios (falta la migración 110): compra sin envío de entrada")
        return None


def _comprar(a, o, precio, origen):
    with conn() as c:
        pagado = precio if precio is not None else (_precio_acordado(c, a["id"]) or float(a["precio"]))
        tope = float(_ajuste(c, "tope_articulo", 400))
        if pagado > tope:
            return _error(f"{pagado:.0f} € pasa del tope por artículo ({tope:.0f} €)")
        existente = c.execute("""select id from stock where anuncio_id=%s and estado not in ('devuelto','perdido')
                                 order by id desc limit 1""", (a["id"],)).fetchone()
        if existente and o["estado"] in ("aprobada", "comprada"):
            return {"ok": True, "estado": o["estado"], "negociacion_id": None, "stock_id": existente["id"]}
        if o["estado"] in ("descartada", "caducada"):
            return _error(f"la oportunidad está {o['estado']}: vuelve a puntuarla antes de comprar",
                          estado=o["estado"])

        d = o["desglose"] or {}
        via = d.get(o["via"]) or {}
        envio = float(via.get("envio_compra") or 0)
        pieza = float(via.get("pieza") or 0)
        gasto_max = float(_ajuste(c, "gasto_max_dia", 500))
        hoy = _gastado_hoy(c)
        if hoy + pagado + envio > gasto_max:
            return _error(f"pasaría del gasto máximo del día ({hoy:.0f} € ya + {pagado + envio:.0f} € > {gasto_max:.0f} €)")
        # beneficio estimado al precio pagado: el de la vía elegida corregido por la diferencia de compra
        beneficio = _beneficio_a_precio(o, via, pagado)
        avisos = []
        if o["maximo"] is not None and pagado > float(o["maximo"]):
            avisos.append(f"pagas {pagado:.0f} €, por encima del máximo recomendado ({float(o['maximo']):.0f} €)")
        r = c.execute("""insert into stock (anuncio_id, ficha_id, titulo, grado, estado, precio_compra, coste_envio,
                           coste_arreglo, arreglo_id, beneficio_estimado, notas)
                         values (%s,%s,%s,%s,'en_camino',%s,%s,%s,%s,%s,%s) returning id""",
                      (a["id"], a["ficha_id"], a["titulo"], a["grado"], pagado, envio,
                       pieza if o["via"] == "B" else 0, o["arreglo_id"], beneficio,
                       f"aprobada desde {origen}; compra real pendiente (la hace Pau)")).fetchone()
        envio_id = _crear_envio_entrada(c, r["id"], envio)
        c.execute("update oportunidades set estado='aprobada' where anuncio_id=%s", (a["id"],))
        c.execute("""update negociaciones set estado='cerrada', precio_acordado=%s, actualizada_en=now()
                     where anuncio_id=%s and estado = any(%s)""", (pagado, a["id"], list(NEGOCIACION_ABIERTA)))
        _anotar(c, a["id"], "comprar", pagado, origen)
    res = {"ok": True, "estado": "aprobada", "negociacion_id": None, "stock_id": r["id"],
           "beneficio_estimado": beneficio, "envio_id": envio_id, "precio": pagado}
    if avisos:
        res["avisos"] = avisos
    return res


def _beneficio_a_precio(o, via: dict, pagado: float) -> float | None:
    """Recalcula el beneficio con el desglose guardado pero al precio pagado."""
    try:
        from .oportunidades import calculo as K
        from .oportunidades.puntuar import cargar_ajustes
        aj = cargar_ajustes()
        arreglo = None
        if via.get("arreglo_id"):
            arreglo = {"id": via["arreglo_id"], "nombre": via.get("arreglo"), "coste_pieza": via["pieza"],
                       "minutos": via.get("minutos") or 0,
                       "exito": via["exito"], "se_hacer": via.get("se_hacer")}
        d = K.desglose_via(precio_venta=float(via["precio_venta"]), compra=pagado, nicho=_nicho(o), aj=aj,
                           mano=float(via.get("envio_compra") or 0) == 0, ref=(o["desglose"] or {}).get("precio_ref") or {},
                           arreglo=arreglo, valor_recuperable=via.get("valor_recuperable"))
        return d["beneficio"]
    except Exception:
        log.exception("beneficio a precio pagado")
        return float(o["beneficio"]) - (pagado - float(o["precio_compra"]))


def _nicho(o) -> str | None:
    with conn() as c:
        r = c.execute("select nicho from anuncios where id=%s", (o["anuncio_id"],)).fetchone()
    return r["nicho"] if r else None


def _negociar(a, o, accion, precio, origen):
    if o["estado"] in ("aprobada", "comprada"):
        return _error("ya está aprobada/comprada", estado=o["estado"])
    if accion == "ofertar" and precio is None:
        return _error("para ofertar hace falta un precio")
    with conn() as c:
        tope = float(_ajuste(c, "tope_articulo", 400))
        if accion == "ofertar" and precio > tope:
            return _error(f"{precio:.0f} € pasa del tope por artículo ({tope:.0f} €)")
        if accion == "ofertar":
            c.execute("update oportunidades set estado='negociando', apertura=%s where anuncio_id=%s",
                      (precio, a["id"]))
        else:
            c.execute("update oportunidades set estado='negociando' where anuncio_id=%s", (a["id"],))
        _anotar(c, a["id"], accion, precio, origen)
        abierta = c.execute("""select id from negociaciones where anuncio_id=%s and estado = any(%s)
                               order by id desc limit 1""", (a["id"], list(NEGOCIACION_ABIERTA))).fetchone()
        if abierta and accion == "ofertar":
            c.execute("update negociaciones set apertura=%s, actualizada_en=now() where id=%s",
                      (precio, abierta["id"]))
    res = {"ok": True, "estado": "negociando", "negociacion_id": None, "stock_id": None}
    if abierta:
        res["negociacion_id"] = abierta["id"]
        return res
    try:
        from .negociador import preparar     # lo escribe el agente negociador (modo borrador: no envía nada)
    except ImportError:
        res["aviso"] = "el negociador aún no está disponible: queda en 'negociando' sin borrador"
        return res
    try:
        res["negociacion_id"] = preparar(a["id"])
    except Exception as e:
        log.exception("negociador.preparar(%s)", a["id"])
        res["aviso"] = f"no se pudo preparar la negociación: {e}"
    return res
