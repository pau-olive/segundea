"""Oportunidades: lista con filtros, ficha completa y acciones (comprar/negociar/ofertar/descartar/vista)."""
import logging
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field, model_validator

from ... import config
from ...db import conn
from ..comun import (ErrorApi, ok, modulo, lista_param, zona, anuncio, no_encontrado,
                     SQL_DISTANCIA, SQL_FOTO, SQL_ANUNCIO_CORTO)

from ...oportunidades.calculo import BANDERAS_FUERA_DE_FIABLES

router = APIRouter()
log = logging.getLogger("segundea.api")

ESTADOS = {"nueva", "vista", "negociando", "aprobada", "comprada", "descartada", "caducada"}
RIESGOS = {"bajo", "medio", "alto"}
ORDENES = {
    "nota": "o.nota desc, o.beneficio desc",
    "beneficio": "o.beneficio desc, o.nota desc",
    "rentabilidad": "o.rentabilidad desc, o.nota desc",
    "dias": "o.dias_venta asc nulls last, o.nota desc",
    "recientes": "coalesce(a.publicado_en, a.primera_vez) desc",
}

# Oportunidad = fila de oportunidades + datos del anuncio que pinta la lista
SQL_OPORTUNIDAD = f"""o.*, a.titulo, {SQL_FOTO} as foto, a.url, coalesce(f.nicho, a.nicho) as nicho,
  f.nombre as ficha_nombre, a.ficha_id, a.grado, a.ciudad, a.envio, a.publicado_en, a.precio as precio_anuncio,
  a.estado as estado_anuncio, a.ultima_revision, round(({SQL_DISTANCIA})::numeric, 1) as distancia_km,
  case when v.valoraciones is null then null
       else jsonb_build_object('valoraciones', v.valoraciones, 'nota', round(coalesce(v.nota, 0), 2),
                               'vendidos', coalesce(v.vendidos, 0), 'denuncias', coalesce(v.denuncias, 0),
                               'actualizado_en', v.actualizado_en) end as vendedor"""
SQL_DESDE = """from oportunidades o join anuncios a on a.id = o.anuncio_id left join fichas f on f.id = a.ficha_id
  left join vendedores v on v.id = a.vendedor_id"""
# Estados de oportunidad en los que, por defecto, solo se enseñan anuncios que siguen a la venta (13/11: salían
# anuncios ya borrados, «producto no encontrado» al abrirlos)
ESTADOS_SOLO_ACTIVOS = {"nueva", "vista"}


@router.get("/api/oportunidades")
def lista(nicho: str | None = None,
          via: Literal["A", "B", "todas"] = "todas",
          min_beneficio: float | None = None,
          min_rentabilidad: float | None = None,
          max_precio: float | None = Query(None, ge=0),
          riesgo: str | None = Query(None, description="bajo,medio,alto (separados por coma)"),
          envio: bool | None = None,
          mano: bool | None = Query(None, description="true: solo dentro de zona.radio_km_mano"),
          estado: str | None = Query("nueva,vista", description="estados separados por coma, o «todas»"),
          orden: Literal["nota", "beneficio", "rentabilidad", "dias", "recientes"] = "beneficio",
          q: str | None = Query(None, max_length=100, description="texto en el título o el producto"),
          grado: str | None = Query(None, description="A,B,C,D (separados por coma)"),
          max_km: float | None = Query(None, ge=0, description="distancia máxima desde la zona de Pau"),
          max_dias: float | None = Query(None, ge=0, description="días estimados de venta como máximo"),
          fiables: bool | None = Query(None, description="true: sin confianza baja ni precio sospechoso"),
          con_ventas: bool | None = Query(None, description="true: solo productos con ventas reales detectadas"),
          sin_banderas: str | None = Query(None, description="banderas a excluir, separadas por coma"),
          min_valoraciones: int | None = Query(None, ge=0, description="valoraciones mínimas del vendedor"),
          min_nota_vendedor: float | None = Query(None, ge=0, le=5, description="nota media mínima del vendedor (0-5)"),
          con_valoraciones: bool | None = Query(None, description="true: vendedor con alguna valoración; false: sin ninguna"),
          solo_activos: bool | None = Query(None, description="solo anuncios aún a la venta (activo/reservado); "
                                                              "por defecto sí si se piden solo nueva/vista"),
          limit: int = Query(50, ge=1, le=200),
          offset: int = Query(0, ge=0)):
    donde, p = [], {}
    estados = None
    if estado and estado.strip() != "todas":
        estados = p["estados"] = lista_param(estado, ESTADOS, "estado")
        donde.append("o.estado = any(%(estados)s)")
    if solo_activos is None:
        solo_activos = bool(estados) and set(estados) <= ESTADOS_SOLO_ACTIVOS
    if solo_activos:
        donde.append("a.estado in ('activo','reservado')")
    if min_valoraciones is not None:
        p["min_valoraciones"] = min_valoraciones
        donde.append("coalesce(v.valoraciones, 0) >= %(min_valoraciones)s")
    if min_nota_vendedor is not None:
        p["min_nota_vendedor"] = min_nota_vendedor
        donde.append("coalesce(v.nota, 0) >= %(min_nota_vendedor)s")
    if con_valoraciones is True:
        donde.append("coalesce(v.valoraciones, 0) > 0")
    elif con_valoraciones is False:
        donde.append("v.valoraciones = 0")
    if nicho:
        p["nicho"] = nicho
        donde.append("coalesce(f.nicho, a.nicho) = %(nicho)s")
    if via != "todas":
        p["via"] = via
        donde.append("o.via = %(via)s")
    if min_beneficio is not None:
        p["min_beneficio"] = min_beneficio
        donde.append("o.beneficio >= %(min_beneficio)s")
    if min_rentabilidad is not None:
        p["min_rentabilidad"] = min_rentabilidad
        donde.append("o.rentabilidad >= %(min_rentabilidad)s")
    if max_precio is not None:
        p["max_precio"] = max_precio
        donde.append("o.precio_compra <= %(max_precio)s")
    riesgos = lista_param(riesgo, RIESGOS, "riesgo")
    if riesgos:
        p["riesgos"] = riesgos
        donde.append("o.riesgo = any(%(riesgos)s)")
    if envio is not None:
        p["envio"] = envio
        donde.append("a.envio is not distinct from %(envio)s" if envio else "a.envio is not true")
    if q and q.strip():
        p["patron"] = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        donde.append("(a.titulo ilike %(patron)s or f.nombre ilike %(patron)s)")
    grados = [g.strip().upper() for g in (grado or "").split(",") if g.strip().upper() in ("A", "B", "C", "D")]
    if grados:
        p["grados"] = grados
        donde.append("a.grado = any(%(grados)s)")
    if max_dias is not None:
        p["max_dias"] = max_dias
        donde.append("o.dias_venta <= %(max_dias)s")
    excluir = [b.strip() for b in (sin_banderas or "").split(",") if b.strip()]
    if fiables:
        excluir += list(BANDERAS_FUERA_DE_FIABLES)
    if con_ventas:
        excluir.append("sin_ventas_reales")
    if excluir:
        p["excluir"] = sorted(set(excluir))
        donde.append("not (coalesce(o.banderas, '[]'::jsonb) ?| %(excluir)s)")
    with conn() as c:
        z = zona(c)
        p.update(z_lat=z["lat"], z_lon=z["lon"])
        if max_km is not None:
            p["max_km"] = max_km
            donde.append(f"{SQL_DISTANCIA} <= %(max_km)s")
        if mano:
            p["radio"] = z["radio_km_mano"]
            donde.append(f"{SQL_DISTANCIA} <= %(radio)s")
        where = ("where " + " and ".join(donde)) if donde else ""
        total = c.execute(f"select count(*) as n {SQL_DESDE} {where}", p).fetchone()["n"]
        items = c.execute(f"select {SQL_OPORTUNIDAD} {SQL_DESDE} {where} order by {ORDENES[orden]}, o.anuncio_id "
                          f"limit %(limit)s offset %(offset)s", {**p, "limit": limit, "offset": offset}).fetchall()
    return ok({"total": total, "limit": limit, "offset": offset, "items": items})


def _estimar(ficha_id: int, grado: str, extras: dict | None, excluir: list[str] | None = None) -> tuple[dict | None, str | None]:
    """mercado.estimar() si el módulo existe; si no, (None, motivo) y la ficha se ve igual."""
    try:
        estimar = modulo("mercado", "estimar")
        try:
            return estimar(ficha_id, grado, extras or {}, excluir=excluir or []), None
        except TypeError:                    # mercado antiguo sin `excluir`
            return estimar(ficha_id, grado, extras or {}), None
    except ErrorApi as e:
        return None, e.error
    except Exception as e:
        return None, f"mercado.estimar falló: {e}"


REVISAR_SI_MAS_DE_MIN = 10      # al abrir el detalle, si la última revisión es más vieja, se mira en Wallapop


def revisar_al_abrir(anuncio_id: str) -> str | None:
    """Si el anuncio (de Wallapop, aún a la venta) no se ha revisado en los últimos 10 min, lo mira ahora: una sola
    petición, con el limitador y sin esperar turno (si no hay ficha libre o Wallapop está frenado, no se mira).
    Si ya no existe o está vendido, el radar lo marca y caduca la oportunidad. Devuelve qué pasó (o None)."""
    if not anuncio_id.startswith("wallapop:") or config.DEMO:
        return None
    with conn() as c:
        a = c.execute(f"""select estado, plataforma,
                             ultima_revision is null or ultima_revision < now() - interval '{REVISAR_SI_MAS_DE_MIN} minutes' as viejo
                          from anuncios where id = %s""", (anuncio_id,)).fetchone()
    if not a or a["plataforma"] != "wallapop" or a["estado"] not in ("activo", "reservado") or not a["viejo"]:
        return None
    try:
        from ...radar import main as radar_main, seguimiento
        fichas, pausado = radar_main.fichas_libres()
        if pausado or fichas < 1:
            return "sin_turno"
        r = seguimiento.revisar_uno(anuncio_id, intentos=1)
        return "revisado" if r["existe"] else "no_existe"
    except Exception as e:  # noqa: BLE001 — la ficha se enseña igual con lo que haya
        log.warning("revisar al abrir %s: %s", anuncio_id, e)
        return "error"


@router.get("/api/oportunidades/{anuncio_id}")
def detalle(anuncio_id: str):
    revision = revisar_al_abrir(anuncio_id)
    with conn() as c:
        z = zona(c)
        op = c.execute(f"select {SQL_OPORTUNIDAD} {SQL_DESDE} where o.anuncio_id = %(id)s",
                       {"id": anuncio_id, "z_lat": z["lat"], "z_lon": z["lon"]}).fetchone()
        if not op:
            raise no_encontrado("La oportunidad")
        an = anuncio(c, anuncio_id)
    mercado, error_mercado = (None, "el anuncio no tiene ficha ni grado") \
        if not (an["ficha_id"] and an["grado"]) else _estimar(an["ficha_id"], an["grado"], an["extras"], [an["id"]])
    ids = [i for i in (mercado or {}).get("comparables") or [] if isinstance(i, str)][:50]
    with conn() as c:
        if ids:
            comparables = c.execute(f"select {SQL_ANUNCIO_CORTO} from anuncios a where a.id = any(%s) "
                                    f"order by array_position(%s, a.id)", (ids, ids)).fetchall()
        elif an["ficha_id"]:
            # sin estimar(): parecidos de la misma ficha y grado (terminados primero, que son ventas)
            comparables = c.execute(f"""select {SQL_ANUNCIO_CORTO} from anuncios a
                where a.ficha_id = %s and a.grado is not distinct from %s and a.id <> %s
                order by (a.estado = 'activo'), coalesce(a.fin_en, a.ultima_vez) desc limit 20""",
                                    (an["ficha_id"], an["grado"], anuncio_id)).fetchall()
        else:
            comparables = []
        ofertas = ofertas_de(c, op)
    return ok({**op, "anuncio": an, "mercado": mercado, "mercado_error": error_mercado, "comparables": comparables,
               "ofertas": ofertas, "revision_al_abrir": revision,
               "disponible": op["estado_anuncio"] in ("activo", "reservado"),
               "precio_acordado": ofertas["comprar_por"] if ofertas["comprar_por"] != ofertas["pedido"] else None})


def _escalera_simple(apertura: float, maximo: float) -> list[float]:
    """Reserva si no está segundea.negociador.estrategia: 3-4 pasos con subidas decrecientes."""
    if maximo - apertura < 1:
        return [apertura]
    pasos = [apertura]
    for p in (0.5, 0.8, 1.0):
        v = float(round(apertura + (maximo - apertura) * p))
        if v > pasos[-1]:
            pasos.append(v)
    return pasos


def ofertas_de(c, op: dict) -> dict:
    """Cantidad propia de cada anuncio: la apertura sugerida, la escalera hasta el máximo (la misma que usa
    el negociador) y lo que pide el vendedor. `comprar_por` = lo acordado en la negociación, o lo pedido."""
    pedido = float(op["precio_compra"])
    r = c.execute("select valor from ajustes where clave = 'tope_articulo'").fetchone()
    tope = float(r["valor"]) if r and isinstance(r["valor"], (int, float)) else None
    acordado = c.execute("""select precio_acordado from negociaciones where anuncio_id = %s
                            and precio_acordado is not null and estado <> 'cancelada'
                            order by actualizada_en desc, id desc limit 1""", (op["anuncio_id"],)).fetchone()
    try:
        from ...negociador import estrategia as E
        apertura, maximo = E.limites(op["apertura"], op["maximo"], pedido, tope)
        escalera = E.escalera(apertura, maximo)
    except ImportError:
        maximo = min(float(op["maximo"] or pedido * 0.85), pedido, tope or pedido)
        apertura = min(float(op["apertura"] or maximo * 0.82), maximo)
        escalera = _escalera_simple(apertura, maximo)
    return {"sugerida": apertura, "escalera": escalera, "maximo": maximo, "pedido": pedido,
            "comprar_por": float(acordado["precio_acordado"]) if acordado else pedido}


class Accion(BaseModel):
    accion: Literal["comprar", "negociar", "ofertar", "descartar", "vista"]
    precio: float | None = Field(None, gt=0, le=100000)

    @model_validator(mode="after")
    def _ofertar_con_precio(self):
        if self.accion == "ofertar" and self.precio is None:
            raise ValueError("para «ofertar» hace falta el precio")
        return self


@router.post("/api/oportunidades/{anuncio_id}/accion")
def accion(anuncio_id: str, cuerpo: Accion):
    with conn() as c:
        if not c.execute("select 1 from oportunidades where anuncio_id = %s", (anuncio_id,)).fetchone():
            raise no_encontrado("La oportunidad")
    aplicar_accion = modulo("acciones", "aplicar_accion")
    try:
        r = aplicar_accion(anuncio_id, cuerpo.accion, precio=cuerpo.precio, origen="web")
    except (ValueError, PermissionError) as e:   # tope por artículo, gasto del día, estado que no toca...
        raise ErrorApi(409, str(e) or "No se puede hacer esa acción ahora")
    except LookupError as e:
        raise ErrorApi(404, str(e) or "No existe")
    r = dict(r or {})
    if r.get("ok") is False:
        raise ErrorApi(409, r.get("error") or "No se puede hacer esa acción ahora", **{k: v for k, v in r.items()
                                                                                       if k not in ("ok", "error")})
    extra = {k: r[k] for k in ("envio_id", "precio", "beneficio_estimado", "avisos", "aviso") if k in r}
    return ok({"ok": True, "estado": r.get("estado"), "negociacion_id": r.get("negociacion_id"),
               "stock_id": r.get("stock_id"), **extra})
