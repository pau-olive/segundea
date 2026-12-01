"""Envíos: entradas (compras que me llegan) y salidas (ventas que mando).
GET /api/envios?sentido=&estado= · PATCH /api/envios/{id} (las fechas se ponen solas al cambiar de estado)."""
import datetime as dt
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ...db import conn
from ..comun import ErrorApi, ok, lista_param, no_encontrado, MADRID

router = APIRouter()

Estado = Literal["pendiente", "preparando", "enviado", "en_transito", "entregado", "confirmado", "incidencia",
                 "devuelto"]
ESTADOS = set(Estado.__args__)

SQL_ENVIO = """select e.*, s.titulo, coalesce(a.imagenes->>0, s.fotos->>0) as foto,
       case when e.sentido = 'entrada' then s.precio_compra else s.precio_venta end as precio,
       case when e.sentido = 'entrada' then a.ciudad end as contraparte_ciudad,
       s.estado as stock_estado, s.anuncio_id, (e.sentido = 'salida' and e.estado = 'confirmado') as dinero_liberado
  from envios e join stock s on s.id = e.stock_id left join anuncios a on a.id = s.anuncio_id"""

# Contadores (los usa también /api/resumen)
SQL_CONTADORES = """select
  count(*) filter (where sentido = 'salida' and estado in ('pendiente','preparando')) as por_enviar,
  count(*) filter (where sentido = 'entrada' and estado in ('pendiente','preparando','enviado','en_transito'))
      as en_camino_a_mi,
  count(*) filter (where estado = 'incidencia') as incidencias,
  count(*) filter (where sentido = 'salida' and estado = 'entregado') as sin_confirmar
  from envios"""


def contadores(c) -> dict:
    return dict(c.execute(SQL_CONTADORES).fetchone())


def dias_habiles(desde: dt.datetime, n: int) -> dt.datetime:
    """`desde` + n días hábiles (lunes a viernes, hora de España); misma hora del día."""
    d = desde.astimezone(MADRID)
    while n > 0:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def crear_salida(c, stock_id: int, plazo_dias: int = 3) -> int:
    r = c.execute("""insert into envios (stock_id, sentido, estado, plazo_envio) values (%s, 'salida', 'pendiente', %s)
                     returning id""", (stock_id, dias_habiles(dt.datetime.now(MADRID), plazo_dias))).fetchone()
    return r["id"]


def uno(c, envio_id: int) -> dict:
    e = c.execute(SQL_ENVIO + " where e.id = %s", (envio_id,)).fetchone()
    if not e:
        raise no_encontrado("El envío")
    return e


@router.get("/api/envios")
def lista(sentido: Literal["entrada", "salida"] | None = None,
          estado: str | None = Query(None, description="estados separados por coma, o «abiertos»"),
          stock_id: int | None = None,
          limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)):
    donde, p = [], {"l": limit, "o": offset}
    if sentido:
        donde.append("e.sentido = %(sentido)s")
        p["sentido"] = sentido
    if estado == "abiertos":
        donde.append("e.estado not in ('confirmado','devuelto')")
    else:
        estados = lista_param(estado, ESTADOS, "estado")
        if estados:
            donde.append("e.estado = any(%(estados)s)")
            p["estados"] = estados
    if stock_id is not None:
        donde.append("e.stock_id = %(stock_id)s")
        p["stock_id"] = stock_id
    where = ("where " + " and ".join(donde)) if donde else ""
    with conn() as c:
        # primero lo urgente: incidencias, luego por plazo de envío, luego lo más nuevo
        items = c.execute(SQL_ENVIO + f""" {where}
            order by (e.estado = 'incidencia') desc, e.plazo_envio asc nulls last, e.creado_en desc, e.id desc
            limit %(l)s offset %(o)s""", p).fetchall()
        cont = contadores(c)
    return ok({"items": items, "contadores": cont})


class EnvioCambio(BaseModel):
    estado: Estado | None = None
    transportista: str | None = Field(None, max_length=100)
    seguimiento: str | None = Field(None, max_length=200)
    coste: float | None = Field(None, ge=0, le=1000)
    notas: str | None = Field(None, max_length=5000)


# fecha que se pone sola al llegar a cada estado (y las anteriores, si faltan)
FECHAS = {"enviado": ["enviado_en"], "en_transito": ["enviado_en"], "entregado": ["enviado_en", "entregado_en"],
          "confirmado": ["enviado_en", "entregado_en", "confirmado_en"]}


@router.patch("/api/envios/{envio_id}")
def cambiar(envio_id: int, cuerpo: EnvioCambio):
    datos = cuerpo.model_dump(exclude_unset=True)
    if "estado" in datos and datos["estado"] is None:
        raise ErrorApi(422, "«estado» no puede quedar vacío")
    if not datos:
        raise ErrorApi(422, "No hay nada que cambiar")
    with conn() as c:
        e = c.execute("select * from envios where id = %s for update", (envio_id,)).fetchone()
        if not e:
            raise no_encontrado("El envío")
        nuevo = datos.get("estado")
        sets = [f"{k} = %({k})s" for k in datos]
        if nuevo and nuevo != e["estado"]:
            for col in FECHAS.get(nuevo, []):
                if e[col] is None:
                    sets.append(f"{col} = now()")
        c.execute(f"update envios set {', '.join(sets)} where id = %(id)s", {**datos, "id": envio_id})
        s = c.execute("select * from stock where id = %s", (e["stock_id"],)).fetchone()
        # el coste del envío va a las cuentas del stock
        if "coste" in datos and datos["coste"] is not None:
            col = "coste_envio" if e["sentido"] == "entrada" else "envio_venta"
            c.execute(f"update stock set {col} = %s where id = %s", (datos["coste"], s["id"]))
        # entrada entregada ⇒ ya está en casa (y la oportunidad aprobada pasa a comprada)
        if e["sentido"] == "entrada" and nuevo in ("entregado", "confirmado") and s["estado"] == "en_camino":
            c.execute("update stock set estado = 'en_casa' where id = %s", (s["id"],))
            if s["anuncio_id"]:
                c.execute("update oportunidades set estado = 'comprada' where anuncio_id = %s and estado = 'aprobada'",
                          (s["anuncio_id"],))
        return ok(uno(c, envio_id))
