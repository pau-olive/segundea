"""Correcciones de Pau: corregir ficha/grado/problema de un anuncio, ventas falsas o mal de precio, el precio real
de una ficha y chollos falsos. El efecto en la base es inmediato; el recálculo del precio de la ficha y de las
oportunidades va en segundo plano (no hace esperar a la interfaz). Ver segundea/correcciones.py."""
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Query
from pydantic import BaseModel, Field

from ..comun import ErrorApi, ok, no_encontrado
from ... import correcciones as K

router = APIRouter()

Tipo = Literal["ficha", "grado", "problema", "venta_falsa", "precio_venta", "precio_ficha", "chollo_falso"]


class Correccion(BaseModel):
    tipo: Tipo
    anuncio_id: str | None = Field(None, max_length=200)
    valor: dict = Field(default_factory=dict)
    motivo: str | None = Field(None, max_length=1000)


@router.post("/api/correcciones", status_code=201)
def crear(cuerpo: Correccion, fondo: BackgroundTasks):
    try:
        r = K.crear(cuerpo.tipo, cuerpo.valor, anuncio_id=cuerpo.anuncio_id, motivo=cuerpo.motivo)
    except K.ErrorCorreccion as e:
        raise ErrorApi(422, str(e))
    fondo.add_task(K.recalcular_efecto, r["recalcular"])
    return ok({"ok": True, "correccion": r["correccion"], "recalculando": r["recalcular"]}, status=201)


@router.get("/api/correcciones")
def lista(tipo: Tipo | None = None, anuncio_id: str | None = None, ficha_id: int | None = None,
          deshechas: bool = False, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    return ok(K.listar(tipo=tipo, anuncio_id=anuncio_id, ficha_id=ficha_id, incluir_deshechas=deshechas,
                       limit=limit, offset=offset))


@router.get("/api/correcciones/opciones")
def opciones():
    """Lo que se puede elegir en la hoja «Corregir» (para que web y app no se desincronicen)."""
    return ok({"tipos": list(K.TIPOS), "grados": list(K.GRADOS), "problemas": list(K.PROBLEMAS),
               "dias_precio_manual": K.DIAS_PRECIO_MANUAL})


@router.delete("/api/correcciones/{correccion_id}")
def deshacer(correccion_id: int, fondo: BackgroundTasks):
    try:
        r = K.deshacer(correccion_id)
    except KeyError:
        raise no_encontrado("La corrección")
    fondo.add_task(K.recalcular_efecto, r["recalcular"])
    return ok({"ok": True, "correccion": r["correccion"], "recalculando": r["recalcular"]})
