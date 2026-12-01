"""Stock: lo comprado, de camino a vendido. GET lista · POST alta a mano · PATCH cambios."""
import datetime as dt
from typing import Literal

import psycopg
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ...db import conn
from ..comun import ErrorApi, ok, lista_param, no_encontrado, SQL_FOTO
from .cuentas import cuentas_venta, _iva_activo

router = APIRouter()

Estado = Literal["en_camino", "en_casa", "arreglando", "fotos", "publicado", "vendido", "devuelto", "perdido"]
ESTADOS = set(Estado.__args__)

SQL_STOCK = f"""select s.*, coalesce({SQL_FOTO}, s.fotos->>0) as foto, a.url, f.nombre as ficha_nombre,
                       coalesce(f.nicho, a.nicho) as nicho
                from stock s left join anuncios a on a.id = s.anuncio_id left join fichas f on f.id = s.ficha_id"""


def _con_cuentas(fila: dict, iva: bool) -> dict:
    """Añade el coste total y, si está vendido, el beneficio real (con IVA REBU)."""
    coste = sum(float(fila[k] or 0) for k in ("precio_compra", "coste_envio", "coste_arreglo"))
    extra = {"coste_total": round(coste, 2), "beneficio_real": None}
    if fila["estado"] == "vendido" and fila["precio_venta"] is not None:
        extra["beneficio_real"] = round(cuentas_venta(fila, iva)["beneficio"], 2)
    return {**fila, **extra}


def _uno(c, stock_id: int) -> dict:
    f = c.execute(SQL_STOCK + " where s.id = %s", (stock_id,)).fetchone()
    if not f:
        raise no_encontrado("Esa pieza de stock")
    return _con_cuentas(f, _iva_activo(c))


@router.get("/api/stock")
def lista(estado: str | None = Query(None, description="estados separados por coma"),
          limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)):
    estados = lista_param(estado, ESTADOS, "estado")
    with conn() as c:
        filas = c.execute(SQL_STOCK + (" where s.estado = any(%(e)s)" if estados else "") +
                          " order by s.comprado_en desc, s.id desc limit %(l)s offset %(o)s",
                          {"e": estados, "l": limit, "o": offset}).fetchall()
        iva = _iva_activo(c)
    return ok({"items": [_con_cuentas(f, iva) for f in filas]})


Dinero = Field(None, ge=0, le=100000)


class StockNuevo(BaseModel):
    titulo: str = Field(..., min_length=1, max_length=300)
    precio_compra: float = Field(..., ge=0, le=100000)
    anuncio_id: str | None = None
    ficha_id: int | None = None
    grado: Literal["A", "B", "C", "D"] | None = None
    estado: Estado = "en_camino"
    comprado_en: dt.datetime | None = None
    coste_envio: float = Field(0, ge=0, le=10000)
    coste_arreglo: float = Field(0, ge=0, le=10000)
    arreglo_id: str | None = None
    beneficio_estimado: float | None = Field(None, ge=-100000, le=100000)
    notas: str | None = Field(None, max_length=5000)


class StockCambio(BaseModel):
    titulo: str | None = Field(None, min_length=1, max_length=300)
    estado: Estado | None = None
    grado: Literal["A", "B", "C", "D"] | None = None
    ficha_id: int | None = None
    precio_compra: float | None = Dinero
    coste_envio: float | None = Dinero
    coste_arreglo: float | None = Dinero
    arreglo_id: str | None = None
    minutos_reales: int | None = Field(None, ge=0, le=100000)
    beneficio_estimado: float | None = Field(None, ge=-100000, le=100000)
    precio_publicado: float | None = Dinero
    publicado_en: dt.datetime | None = None
    vendido_en: dt.datetime | None = None
    precio_venta: float | None = Dinero
    comision: float | None = Dinero
    envio_venta: float | None = Dinero
    fotos: list[str] | None = None
    notas: str | None = Field(None, max_length=5000)


def _error_fk(e: psycopg.Error) -> ErrorApi:
    texto = str(getattr(e.diag, "message_detail", "") or e)
    return ErrorApi(422, f"Referencia que no existe (anuncio, ficha o arreglo): {texto}")


@router.post("/api/stock")
def crear(cuerpo: StockNuevo):
    datos = cuerpo.model_dump(exclude_none=True)
    cols = list(datos)
    try:
        with conn() as c:
            r = c.execute(f"insert into stock ({', '.join(cols)}) values ({', '.join('%(' + k + ')s' for k in cols)})"
                          " returning id", datos).fetchone()
            return ok(_uno(c, r["id"]), status=201)
    except psycopg.errors.ForeignKeyViolation as e:
        raise _error_fk(e)


@router.patch("/api/stock/{stock_id}")
def cambiar(stock_id: int, cuerpo: StockCambio):
    import json
    datos = cuerpo.model_dump(exclude_unset=True)
    for k in ("titulo", "estado", "precio_compra", "coste_envio", "coste_arreglo", "comision", "envio_venta", "fotos"):
        if k in datos and datos[k] is None:
            raise ErrorApi(422, f"«{k}» no puede quedar vacío")
    if not datos:
        raise ErrorApi(422, "No hay nada que cambiar")
    if "fotos" in datos:
        datos["fotos"] = json.dumps(datos["fotos"])
    try:
        with conn() as c:
            actual = c.execute("select * from stock where id = %s for update", (stock_id,)).fetchone()
            if not actual:
                raise no_encontrado("Esa pieza de stock")
            # fechas automáticas al pasar de estado
            if datos.get("estado") == "publicado" and not actual["publicado_en"] and "publicado_en" not in datos:
                datos["publicado_en"] = dt.datetime.now(dt.timezone.utc)
            if datos.get("estado") == "vendido":
                if not actual["vendido_en"] and "vendido_en" not in datos:
                    datos["vendido_en"] = dt.datetime.now(dt.timezone.utc)
                if datos.get("precio_venta", actual["precio_venta"]) is None:
                    raise ErrorApi(422, "Para marcarlo vendido hace falta el precio_venta")
            sets = ", ".join(f"{k} = %({k})s" + ("::jsonb" if k == "fotos" else "") for k in datos)
            c.execute(f"update stock set {sets} where id = %(id)s", {**datos, "id": stock_id})
            # ya en casa (o más allá): la oportunidad aprobada pasa a «comprada»
            if actual["anuncio_id"] and datos.get("estado") not in (None, "en_camino", "devuelto", "perdido"):
                c.execute("update oportunidades set estado = 'comprada' where anuncio_id = %s and estado = 'aprobada'",
                          (actual["anuncio_id"],))
            return ok(_uno(c, stock_id))
    except psycopg.errors.ForeignKeyViolation as e:
        raise _error_fk(e)
