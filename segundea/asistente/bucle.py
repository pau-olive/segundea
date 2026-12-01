"""Bucle de conversación con Claude Opus: streaming + herramientas, guardando cada turno (solo añadiendo).

`conversar()` es un generador asíncrono de eventos del contrato:
  {"tipo":"texto","delta":".."} · {"tipo":"herramienta","nombre":..} · {"tipo":"fin","conversacion":uuid}
  · {"tipo":"error","error":".."}
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from typing import AsyncIterator

import anthropic

from .. import config
from ..db import ajuste
from . import historial
from .herramientas import HERRAMIENTAS, ejecutar
from .prompt import SISTEMA

log = logging.getLogger("segundea.asistente")

MAX_TOKENS = 64000          # streaming: margen para el pensamiento + la respuesta
ESFUERZO = "medium"         # Opus 5.5 lo trae por defecto, pero lo fijamos explícito
MAX_RONDAS = 12             # rondas de herramientas por pregunta
MAX_REINTENTOS_JSON = 2
BETAS = ["server-side-fallback-2026-07-01"]   # fallbacks="default": si un clasificador rechaza, otro modelo sigue

DESACTIVADO = "El asistente está desactivado: falta activar la IA en Ajustes"

# system como bloque con cache_control: cachea tools + system (prefijo fijo)
_SISTEMA = [{"type": "text", "text": SISTEMA, "cache_control": {"type": "ephemeral"}}]


def ia_disponible() -> bool:
    return bool(config.ANTHROPIC_API_KEY) and ajuste("ia_activa", False) is True


def crear_cliente() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY, max_retries=2, timeout=300.0)


def _parametros(mensajes: list[dict]) -> dict:
    return dict(
        model=config.MODELO_ASISTENTE,
        max_tokens=MAX_TOKENS,
        system=_SISTEMA,
        tools=HERRAMIENTAS,
        messages=mensajes,
        thinking={"type": "adaptive"},
        output_config={"effort": ESFUERZO},
        cache_control={"type": "ephemeral"},   # caché automática del último bloque (historial que crece)
        betas=BETAS,
        fallbacks="default",
    )


def _error_api(e: Exception) -> str:
    """Cadena de errores de más específico a más general."""
    if isinstance(e, anthropic.AuthenticationError):
        return "La clave de Anthropic no es válida (revisa ANTHROPIC_API_KEY)."
    if isinstance(e, anthropic.PermissionDeniedError):
        return "La clave de Anthropic no tiene permiso para este modelo."
    if isinstance(e, anthropic.NotFoundError):
        return f"Anthropic no encuentra el modelo {config.MODELO_ASISTENTE}."
    if isinstance(e, anthropic.RateLimitError):
        espera = e.response.headers.get("retry-after") if e.response is not None else None
        return "Anthropic está limitando las peticiones" + (f"; reintenta en {espera} s." if espera else "; reintenta en un rato.")
    if isinstance(e, anthropic.BadRequestError):
        return f"Anthropic ha rechazado la petición: {e.message}"
    if isinstance(e, anthropic.APIStatusError):
        if e.status_code >= 500:
            return f"Anthropic no responde ahora mismo (error {e.status_code}); prueba otra vez en un momento."
        return f"Error de Anthropic ({e.status_code}): {e.message}"
    if isinstance(e, anthropic.APITimeoutError):
        return "Anthropic ha tardado demasiado en responder; prueba otra vez."
    if isinstance(e, anthropic.APIConnectionError):
        return "No hay conexión con Anthropic."
    return f"Error inesperado: {type(e).__name__}"


def _tool_uses(contenido: list[dict]) -> list[dict]:
    return [b for b in historial.bloques_vigentes(contenido) if b.get("type") == "tool_use"]


async def conversar(cliente, conversacion: uuid.UUID | None, mensaje: str,
                    foto_base64: str | None = None) -> AsyncIterator[dict]:
    conversacion = conversacion or uuid.uuid4()

    # 1) mensaje del usuario: contexto (fecha) + foto + texto
    contenido_usuario = [historial.bloque_contexto()]
    if foto_base64:
        try:
            contenido_usuario.append(await asyncio.to_thread(historial.bloque_imagen, foto_base64))
        except Exception as e:  # noqa: BLE001 — foto ilegible: no se guarda nada
            yield {"tipo": "error", "error": f"No puedo leer la foto: {e}"}
            return
    texto = (mensaje or "").strip() or ("Tásame esto." if foto_base64 else "")
    if not texto:
        yield {"tipo": "error", "error": "El mensaje está vacío."}
        return
    contenido_usuario.append({"type": "text", "text": texto})

    filas = await asyncio.to_thread(historial.cargar, conversacion)
    filas = await asyncio.to_thread(historial.reparar, conversacion, filas)
    await asyncio.to_thread(historial.guardar, conversacion, "user", contenido_usuario)
    mensajes = historial.para_api(filas) + [historial.mensaje_api("user", contenido_usuario)]

    # 2) bucle de herramientas
    reintentos_json = 0
    rondas = 0
    while True:
        try:
            async with cliente.beta.messages.stream(**_parametros(mensajes)) as stream:
                async for ev in stream:
                    if ev.type == "text":
                        yield {"tipo": "texto", "delta": ev.text}
                final = await stream.get_final_message()
            reintentos_json = 0
        except ValueError:
            # JSON de entrada de herramienta imposible de parsear (eager_input_streaming): no hay
            # tool_use_id al que contestar, así que se repite el turno (acotado).
            reintentos_json += 1
            if reintentos_json > MAX_REINTENTOS_JSON:
                yield {"tipo": "error", "error": "Claude devolvió datos mal formados varias veces; prueba otra vez."}
                return
            continue
        except anthropic.APIError as e:
            log.warning("asistente: error de API: %s", e)
            yield {"tipo": "error", "error": _error_api(e)}
            return

        contenido = historial.contenido_a_dict(final.content)
        motivo = final.stop_reason

        if motivo == "refusal":
            # Rechazo de toda la cadena (modelo + fallback). No se guarda la salida parcial.
            cat = getattr(getattr(final, "stop_details", None), "category", None)
            yield {"tipo": "error", "error": "Claude no ha querido responder a esto"
                   + (f" (motivo: {cat})." if cat else ".")}
            return

        usos = _tool_uses(contenido)
        if motivo == "max_tokens" and usos:
            # La entrada de la herramienta quedó cortada: no se ejecuta ni se guarda.
            yield {"tipo": "error", "error": "La respuesta se cortó por longitud; pregunta algo más concreto."}
            return

        if motivo == "pause_turn":
            await asyncio.to_thread(historial.guardar, conversacion, "assistant", contenido)
            if (m := historial.mensaje_api("assistant", contenido)) is not None:
                mensajes.append(m)
            continue

        await asyncio.to_thread(historial.guardar, conversacion, "assistant", contenido)
        if (m := historial.mensaje_api("assistant", contenido)) is not None:
            mensajes.append(m)

        if motivo != "tool_use" or not usos:
            if motivo == "max_tokens":
                yield {"tipo": "texto", "delta": "\n\n(respuesta cortada por longitud)"}
            yield {"tipo": "fin", "conversacion": str(conversacion)}
            return

        rondas += 1
        resultados = []
        for uso in usos:
            yield {"tipo": "herramienta", "nombre": uso.get("name")}
            if rondas > MAX_RONDAS:
                salida, es_error = '{"error": "demasiadas consultas en una sola pregunta; responde con lo que tienes"}', True
            else:
                salida, es_error = await asyncio.to_thread(ejecutar, uso.get("name"), uso.get("input"))
            r = {"type": "tool_result", "tool_use_id": uso["id"], "content": salida}
            if es_error:
                r["is_error"] = True
            resultados.append(r)
        # todos los resultados en UN mensaje de usuario
        await asyncio.to_thread(historial.guardar, conversacion, "user", resultados)
        mensajes.append(historial.mensaje_api("user", resultados))
        if rondas > MAX_RONDAS + 1:
            yield {"tipo": "error", "error": "Demasiadas consultas para una sola pregunta."}
            return
