"""Contabilidad (ORIENTATIVA, la revisa el gestor): libro, trimestre, año, gastos con justificante y exportar.
Los cálculos viven en segundea.contabilidad; aquí solo HTTP."""
import datetime as dt
from typing import Literal

import psycopg
from fastapi import APIRouter, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, model_validator

from ...contabilidad import anio as c_anio, libro as c_libro, trimestre as c_trimestre
from ...contabilidad import justificantes as J
from ...contabilidad.exportar import a_csv, a_xlsx
from ...db import conn
from ..comun import ErrorApi, ok, no_encontrado, MADRID

router = APIRouter()

Categoria = Literal["material", "envios", "herramientas", "cuota_autonomo", "gestoria", "ia_software", "transporte",
                    "otros"]


def _anio_actual() -> int:
    return dt.datetime.now(MADRID).year


def _t_actual() -> int:
    return (dt.datetime.now(MADRID).month - 1) // 3 + 1


@router.get("/api/contabilidad/libro")
def libro(desde: dt.date | None = None, hasta: dt.date | None = None,
          tipo: Literal["ingreso", "gasto"] | None = None):
    if desde and hasta and desde > hasta:
        raise ErrorApi(422, "«desde» no puede ser posterior a «hasta»")
    return ok(c_libro(desde, hasta, tipo))


@router.get("/api/contabilidad/trimestre")
def trimestre(anio: int | None = Query(None, ge=2000, le=2100), t: int | None = Query(None, ge=1, le=4)):
    return ok(c_trimestre(anio or _anio_actual(), t or _t_actual()))


@router.get("/api/contabilidad/anio")
def anio(anio: int | None = Query(None, ge=2000, le=2100)):
    return ok(c_anio(anio or _anio_actual()))


# ───────────── gastos ─────────────
class GastoNuevo(BaseModel):
    fecha: dt.date
    concepto: str = Field(..., min_length=1, max_length=300)
    categoria: Categoria = "otros"
    importe: float = Field(..., ge=0, le=1_000_000)
    iva_soportado: float = Field(0, ge=0, le=1_000_000)
    deducible: bool = True
    stock_id: int | None = None
    proveedor: str | None = Field(None, max_length=200)
    notas: str | None = Field(None, max_length=5000)
    justificante_base64: str | None = Field(None, max_length=15_000_000)
    nombre_fichero: str | None = Field(None, max_length=200)

    @model_validator(mode="after")
    def _coherente(self):
        if self.iva_soportado > self.importe:
            raise ValueError("el IVA soportado no puede ser mayor que el importe total")
        if self.justificante_base64 and not self.nombre_fichero:
            raise ValueError("con el justificante hace falta «nombre_fichero» (p. ej. ticket.pdf)")
        return self


class GastoCambio(BaseModel):
    fecha: dt.date | None = None
    concepto: str | None = Field(None, min_length=1, max_length=300)
    categoria: Categoria | None = None
    importe: float | None = Field(None, ge=0, le=1_000_000)
    iva_soportado: float | None = Field(None, ge=0, le=1_000_000)
    deducible: bool | None = None
    stock_id: int | None = None
    proveedor: str | None = Field(None, max_length=200)
    notas: str | None = Field(None, max_length=5000)
    justificante_base64: str | None = Field(None, max_length=15_000_000)
    nombre_fichero: str | None = Field(None, max_length=200)


def _guardar_fichero(b64: str, nombre: str, fecha: dt.date, prefijo: str) -> str:
    try:
        return J.guardar(b64, nombre, fecha, prefijo)
    except J.JustificanteNoValido as e:
        raise ErrorApi(422, f"Justificante no válido: {e}")


def _gasto(c, gasto_id: int) -> dict:
    g = c.execute("select * from gastos where id = %s", (gasto_id,)).fetchone()
    if not g:
        raise no_encontrado("El gasto")
    return {**g, "base": g["importe"] - g["iva_soportado"],
            "justificante_url": f"/api/contabilidad/justificante/{g['justificante']}" if g["justificante"] else None}


def _error_bd(e: psycopg.Error) -> ErrorApi:
    if isinstance(e, psycopg.errors.ForeignKeyViolation):
        return ErrorApi(422, "Ese artículo de stock no existe")
    if isinstance(e, psycopg.errors.CheckViolation):
        return ErrorApi(422, "Datos incoherentes (el IVA soportado no puede pasar del importe)")
    raise e


@router.get("/api/contabilidad/gastos")
def gastos(desde: dt.date | None = None, hasta: dt.date | None = None, categoria: Categoria | None = None,
           stock_id: int | None = None, limit: int = Query(500, ge=1, le=5000), offset: int = Query(0, ge=0)):
    with conn() as c:
        filas = c.execute("""select id from gastos
            where (%(d)s::date is null or fecha >= %(d)s) and (%(h)s::date is null or fecha <= %(h)s)
              and (%(cat)s::text is null or categoria = %(cat)s) and (%(s)s::int is null or stock_id = %(s)s)
            order by fecha desc, id desc limit %(l)s offset %(o)s""",
                          {"d": desde, "h": hasta, "cat": categoria, "s": stock_id, "l": limit, "o": offset}).fetchall()
        return ok({"items": [_gasto(c, f["id"]) for f in filas]})


@router.post("/api/contabilidad/gastos")
def crear_gasto(cuerpo: GastoNuevo):
    datos = cuerpo.model_dump(exclude={"justificante_base64", "nombre_fichero"})
    rel = _guardar_fichero(cuerpo.justificante_base64, cuerpo.nombre_fichero, cuerpo.fecha, "gasto") \
        if cuerpo.justificante_base64 else None
    try:
        with conn() as c:
            r = c.execute("""insert into gastos (fecha, concepto, categoria, importe, iva_soportado, deducible, stock_id,
                               proveedor, notas, justificante)
                             values (%(fecha)s, %(concepto)s, %(categoria)s, %(importe)s, %(iva_soportado)s,
                                     %(deducible)s, %(stock_id)s, %(proveedor)s, %(notas)s, %(j)s) returning id""",
                          {**datos, "j": rel}).fetchone()
            return ok(_gasto(c, r["id"]), status=201)
    except psycopg.Error as e:
        J.borrar(rel)
        raise _error_bd(e)


@router.patch("/api/contabilidad/gastos/{gasto_id}")
def cambiar_gasto(gasto_id: int, cuerpo: GastoCambio):
    datos = cuerpo.model_dump(exclude_unset=True, exclude={"justificante_base64", "nombre_fichero"})
    for k in ("fecha", "concepto", "categoria", "importe", "iva_soportado", "deducible"):
        if k in datos and datos[k] is None:
            raise ErrorApi(422, f"«{k}» no puede quedar vacío")
    if not datos and not cuerpo.justificante_base64:
        raise ErrorApi(422, "No hay nada que cambiar")
    if cuerpo.justificante_base64 and not cuerpo.nombre_fichero:
        raise ErrorApi(422, "Con el justificante hace falta «nombre_fichero»")
    nuevo, viejo = None, None
    try:
        with conn() as c:
            g = c.execute("select * from gastos where id = %s for update", (gasto_id,)).fetchone()
            if not g:
                raise no_encontrado("El gasto")
            if cuerpo.justificante_base64:
                nuevo = _guardar_fichero(cuerpo.justificante_base64, cuerpo.nombre_fichero,
                                         datos.get("fecha") or g["fecha"], "gasto")
                datos["justificante"], viejo = nuevo, g["justificante"]
            if datos:
                sets = ", ".join(f"{k} = %({k})s" for k in datos)
                c.execute(f"update gastos set {sets} where id = %(id)s", {**datos, "id": gasto_id})
            res = _gasto(c, gasto_id)
    except psycopg.Error as e:
        J.borrar(nuevo)
        raise _error_bd(e)
    J.borrar(viejo)
    return ok(res)


@router.delete("/api/contabilidad/gastos/{gasto_id}")
def borrar_gasto(gasto_id: int):
    with conn() as c:
        g = c.execute("delete from gastos where id = %s returning justificante", (gasto_id,)).fetchone()
    if not g:
        raise no_encontrado("El gasto")
    J.borrar(g["justificante"])
    return ok({"ok": True, "id": gasto_id})


# ───────────── facturas de stock ─────────────
class Factura(BaseModel):
    tipo: Literal["compra", "venta"]
    justificante_base64: str = Field(..., min_length=4, max_length=15_000_000)
    nombre_fichero: str = Field(..., min_length=3, max_length=200)


@router.post("/api/contabilidad/stock/{stock_id}/factura")
def factura_stock(stock_id: int, cuerpo: Factura):
    """Adjunta la factura/justificante de compra o de venta de un artículo (stock.factura_compra/venta)."""
    col = "factura_compra" if cuerpo.tipo == "compra" else "factura_venta"
    with conn() as c:
        s = c.execute(f"select id, {col} as actual, comprado_en, vendido_en from stock where id = %s for update",
                      (stock_id,)).fetchone()
        if not s:
            raise no_encontrado("Esa pieza de stock")
        cuando = (s["vendido_en"] if cuerpo.tipo == "venta" else None) or s["comprado_en"]
        rel = _guardar_fichero(cuerpo.justificante_base64, cuerpo.nombre_fichero,
                               cuando.astimezone(MADRID).date(), f"{cuerpo.tipo}-{stock_id}")
        c.execute(f"update stock set {col} = %s where id = %s", (rel, stock_id))
    J.borrar(s["actual"])
    return ok({"ok": True, "stock_id": stock_id, col: rel, "url": f"/api/contabilidad/justificante/{rel}"})


@router.get("/api/contabilidad/justificante/{ruta:path}")
def justificante(ruta: str):
    p = J.ruta_segura(ruta)
    if p is None:
        raise ErrorApi(404, "Ese justificante no existe")
    return FileResponse(p, media_type=J.tipo(p), filename=p.name, content_disposition_type="inline",
                        headers={"Cache-Control": "private, no-store"})


# ───────────── exportar ─────────────
@router.get("/api/contabilidad/exportar")
def exportar(anio: int | None = Query(None, ge=2000, le=2100), t: int | None = Query(None, ge=1, le=4),
             formato: Literal["csv", "xlsx"] = "xlsx"):
    a = anio or _anio_actual()
    nombre = f"segundea_contabilidad_{a}{f'_T{t}' if t else ''}.{formato}"
    if formato == "csv":
        cuerpo, tipo = a_csv(a, t), "text/csv; charset=utf-8"
    else:
        try:
            cuerpo = a_xlsx(a, t)
        except ImportError:
            raise ErrorApi(503, "Falta openpyxl para exportar a Excel; usa formato=csv")
        tipo = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(cuerpo, media_type=tipo, headers={"Content-Disposition": f'attachment; filename="{nombre}"',
                                                      "Cache-Control": "private, no-store"})
