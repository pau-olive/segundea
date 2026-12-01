"""Botones que encolan trabajo (actualizar ficha/nicho, tasar), estado de una tarea y límites."""
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, model_validator

from ...db import conn
from ..comun import ErrorApi, ok, modulo, no_encontrado

router = APIRouter()

TIPOS_BOTON = ("actualizar_ficha", "actualizar_nicho", "tasar")


def _crear(tipo: str, params: dict) -> int:
    """segundea.tareas.crear_tarea con su límite: LimiteSuperado → 429 con reintentar_en_seg."""
    tareas = modulo("tareas", "crear_tarea", "LimiteSuperado")
    crear_tarea, limite = tareas
    try:
        return int(crear_tarea(tipo, params))
    except limite as e:
        seg = int(getattr(e, "reintentar_en_seg", 60) or 60)
        raise ErrorApi(429, str(e) or f"Has llegado al límite de botones por hora; prueba en {seg} s",
                       reintentar_en_seg=seg)


class Actualizar(BaseModel):
    tipo: Literal["ficha", "nicho"]
    id: int | str


@router.post("/api/actualizar")
def actualizar(cuerpo: Actualizar):
    with conn() as c:
        if cuerpo.tipo == "ficha":
            try:
                ficha_id = int(cuerpo.id)
            except (TypeError, ValueError):
                raise ErrorApi(422, "Para tipo «ficha» el id tiene que ser el número de la ficha")
            if not c.execute("select 1 from fichas where id = %s", (ficha_id,)).fetchone():
                raise no_encontrado("La ficha")
            tipo, params = "actualizar_ficha", {"ficha_id": ficha_id}
        else:
            nicho = str(cuerpo.id).strip()
            r = c.execute("select valor from ajustes where clave = 'nichos'").fetchone()
            nichos = r["valor"] if r and isinstance(r["valor"], list) else []
            if nicho not in nichos:
                raise ErrorApi(422, f"Nicho desconocido «{nicho}». Nichos: {', '.join(nichos) or 'ninguno'}")
            tipo, params = "actualizar_nicho", {"nicho": nicho}
    return ok({"tarea_id": _crear(tipo, params)})


class Tasar(BaseModel):
    texto: str = Field("", max_length=2000)
    foto_base64: str | None = Field(None, max_length=12_000_000)   # ~9 MB de imagen

    @model_validator(mode="after")
    def _algo(self):
        if len(self.texto.strip()) < 3 and not self.foto_base64:
            raise ValueError("escribe qué es (p. ej. «ps5 digital con 2 mandos») o manda una foto")
        return self


@router.post("/api/tasar")
def tasar(cuerpo: Tasar):
    params = {"texto": cuerpo.texto.strip()}
    if cuerpo.foto_base64:
        params["foto_base64"] = cuerpo.foto_base64
    return ok({"tarea_id": _crear("tasar", params)})


@router.get("/api/tareas/{tarea_id}")
def tarea(tarea_id: int):
    with conn() as c:
        t = c.execute("""select id, tipo, estado, progreso, resultado, error, creada_en, empezada_en, terminada_en
                         from tareas where id = %s""", (tarea_id,)).fetchone()
    if not t:
        raise no_encontrado("La tarea")
    return ok(t)


@router.get("/api/limites")
def limites():
    with conn() as c:
        r = c.execute("""select (select count(*) from tareas where tipo = any(%s)
                                   and creada_en > now() - interval '1 hour') as usados,
                                (select valor from ajustes where clave = 'limite_botones_hora') as limite""",
                      (list(TIPOS_BOTON),)).fetchone()
        w = c.execute("""select least(capacidad, tokens + extract(epoch from now() - actualizado) * por_segundo)
                                as tokens, capacidad, por_segundo,
                                case when pausado_hasta > now() then pausado_hasta end as pausado_hasta
                         from limitador where clave = 'wallapop'""").fetchone()
    limite = r["limite"] if isinstance(r["limite"], (int, float)) else 20
    return ok({"botones": {"usados_hora": r["usados"], "limite_hora": limite},
               "wallapop": {"tokens": round(float(w["tokens"]), 2), "capacidad": w["capacidad"],
                            "por_segundo": w["por_segundo"], "pausado_hasta": w["pausado_hasta"]} if w else None})
