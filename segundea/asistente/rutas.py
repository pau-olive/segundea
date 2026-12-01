"""Endpoints del asistente. La API los monta con `app.include_router(router)` (las rutas ya llevan /api).

Auth: la API protege el router (Bearer SEGUNDEA_TOKEN). Si se quiere aquí también:
`app.include_router(router, dependencies=[Depends(exigir_token)])`.
"""
from __future__ import annotations

import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .. import config
from . import bucle, historial

router = APIRouter(tags=["asistente"])


def exigir_token(authorization: str | None = Header(default=None)) -> None:
    if not config.API_TOKEN or authorization != f"Bearer {config.API_TOKEN}":
        raise HTTPException(status_code=401, detail="No autorizado")


def cliente_anthropic():
    """Dependencia (se sustituye en las pruebas). None si no hay clave."""
    return bucle.crear_cliente() if config.ANTHROPIC_API_KEY else None


class Pregunta(BaseModel):
    conversacion: uuid.UUID | None = None
    mensaje: str = Field(default="", max_length=8000)
    foto_base64: str | None = Field(default=None, max_length=30_000_000)


def _sse(evento: dict) -> str:
    return f"data: {json.dumps(evento, ensure_ascii=False)}\n\n"


@router.post("/api/asistente")
async def preguntar(p: Pregunta, cliente=Depends(cliente_anthropic)):
    disponible = await asyncio.to_thread(bucle.ia_disponible)

    async def eventos():
        if not disponible or cliente is None:
            yield _sse({"tipo": "error", "error": bucle.DESACTIVADO})
            return
        try:
            async for ev in bucle.conversar(cliente, p.conversacion, p.mensaje, p.foto_base64):
                yield _sse(ev)
        except Exception as e:  # noqa: BLE001 — el stream siempre termina con un evento
            bucle.log.exception("asistente: fallo")
            yield _sse({"tipo": "error", "error": f"Fallo interno del asistente: {type(e).__name__}"})

    return StreamingResponse(eventos(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/api/asistente/{conversacion}")
async def ver_conversacion(conversacion: uuid.UUID):
    filas = await asyncio.to_thread(historial.cargar, conversacion)
    if not filas:
        return JSONResponse({"error": "No existe esa conversación"}, status_code=404)
    return {"mensajes": historial.a_texto(filas)}
