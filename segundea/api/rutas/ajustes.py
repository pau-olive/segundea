"""Ajustes de negocio ({clave: valor}) y catálogo de arreglos."""
import json

from fastapi import APIRouter, Body
from pydantic import BaseModel, Field

from ... import config
from ...db import conn
from ..comun import ErrorApi, ok, no_encontrado

router = APIRouter()


def _todos(c) -> dict:
    return {r["clave"]: r["valor"] for r in c.execute("select clave, valor from ajustes order by clave").fetchall()}


@router.get("/api/ajustes")
def leer():
    with conn() as c:
        return ok(_todos(c))


def _tipo(v) -> str:
    if isinstance(v, bool):
        return "sí/no (true/false)"
    if isinstance(v, (int, float)):
        return "número"
    if isinstance(v, str):
        return "texto"
    if isinstance(v, list):
        return "lista"
    if isinstance(v, dict):
        return "objeto"
    return "nulo"


@router.put("/api/ajustes")
def guardar(cambios: dict = Body(...)):
    """Solo claves que ya existen y con el mismo tipo de valor (no se cuela un texto donde va un número)."""
    if not cambios:
        raise ErrorApi(422, "No hay nada que guardar")
    with conn() as c:
        actuales = _todos(c)
        if config.DEMO and (cambios.get("negociador_modo", "borrador") != "borrador" or cambios.get("compra_auto")):
            raise ErrorApi(403, "En el modo demo el negociador solo trabaja en borrador y no compra solo")
        for k, v in cambios.items():
            if k not in actuales:
                raise ErrorApi(422, f"Ajuste desconocido «{k}»")
            if _tipo(v) != _tipo(actuales[k]):
                raise ErrorApi(422, f"«{k}» tiene que ser {_tipo(actuales[k])}, no {_tipo(v)}")
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v < 0:
                raise ErrorApi(422, f"«{k}» no puede ser negativo")
        for k, v in cambios.items():
            c.execute("update ajustes set valor = %s::jsonb, actualizado = now() where clave = %s",
                      (json.dumps(v, ensure_ascii=False), k))
        return ok(_todos(c))


@router.get("/api/arreglos")
def arreglos():
    with conn() as c:
        return ok({"items": c.execute("select * from arreglos order by activo desc, nombre").fetchall()})


class ArregloCambio(BaseModel):
    se_hacer: bool | None = None
    activo: bool | None = None
    coste_pieza: float | None = Field(None, ge=0, le=1000)
    minutos: int | None = Field(None, ge=1, le=1000)
    exito: float | None = Field(None, ge=0, le=1)
    nombre: str | None = Field(None, min_length=1, max_length=200)


@router.patch("/api/arreglos/{arreglo_id}")
def cambiar_arreglo(arreglo_id: str, cuerpo: ArregloCambio):
    datos = cuerpo.model_dump(exclude_none=True)
    if not datos:
        raise ErrorApi(422, "No hay nada que cambiar")
    with conn() as c:
        sets = ", ".join(f"{k} = %({k})s" for k in datos)
        r = c.execute(f"update arreglos set {sets} where id = %(id)s returning *", {**datos, "id": arreglo_id}).fetchone()
        if not r:
            raise no_encontrado("El arreglo")
        return ok(r)
