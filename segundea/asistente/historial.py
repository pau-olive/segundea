"""Historial de conversaciones en `asistente_mensajes`.

Reglas:
- Solo se AÑADE. Nunca se edita ni se borra un mensaje: el prefijo (system + tools + mensajes previos)
  tiene que ser idéntico byte a byte para que valgan la caché y los bloques de pensamiento.
- Se guarda el `content` tal cual lo devuelve la API (bloques completos: thinking con firma, tool_use,
  text, fallback...). Al reenviarlo se aplica siempre la MISMA transformación determinista
  (`para_api`), que solo quita lo que la API pide no reenviar tras un fallback de modelo.
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
import uuid

from psycopg.types.json import Jsonb

from ..db import conn
from .herramientas import ZONA

PREFIJO_CONTEXTO = "[contexto] "
# Bloques internos del modelo que no se reenvían si quedan antes del último bloque `fallback`.
_INTERNOS = {"thinking", "redacted_thinking", "tool_use"}


def bloque_contexto(ahora: dt.datetime | None = None) -> dict:
    ahora = (ahora or dt.datetime.now(ZONA)).astimezone(ZONA)
    dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    return {"type": "text",
            "text": f"{PREFIJO_CONTEXTO}Ahora es {dias[ahora.weekday()]} {ahora:%Y-%m-%d %H:%M} (hora de España)."}


# ───────────── Fotos ─────────────

_MAX_BYTES = 3_500_000      # margen bajo el límite de 5 MB por imagen de la API
_MAX_LADO = 2048


def _tipo_imagen(datos: bytes) -> str | None:
    if datos[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if datos[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if datos[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "image/webp"
    return None


def bloque_imagen(foto_base64: str) -> dict:
    """Bloque `image` a partir del base64 de la web/app (admite el prefijo data:...;base64,)."""
    if "," in foto_base64[:100] and foto_base64.lstrip().startswith("data:"):
        foto_base64 = foto_base64.split(",", 1)[1]
    try:
        datos = base64.b64decode("".join(foto_base64.split()), validate=True)
    except (ValueError, TypeError) as e:
        raise ValueError("La foto no es base64 válido") from e
    tipo = _tipo_imagen(datos)
    if tipo is None:
        raise ValueError("La foto debe ser JPEG, PNG, GIF o WebP")
    from PIL import Image  # pillow ya está en requirements
    with Image.open(io.BytesIO(datos)) as im:
        grande = max(im.size) > _MAX_LADO
        if len(datos) > _MAX_BYTES or grande:
            im = im.convert("RGB")
            im.thumbnail((_MAX_LADO, _MAX_LADO))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85)
            datos, tipo = buf.getvalue(), "image/jpeg"
    return {"type": "image",
            "source": {"type": "base64", "media_type": tipo, "data": base64.b64encode(datos).decode()}}


# ───────────── Lectura / escritura ─────────────

def guardar(conversacion: uuid.UUID, rol: str, contenido: list[dict]) -> None:
    with conn() as c:
        c.execute("insert into asistente_mensajes (conversacion, rol, contenido) values (%s, %s, %s)",
                  (conversacion, rol, Jsonb(contenido)))


def cargar(conversacion: uuid.UUID) -> list[dict]:
    with conn() as c:
        filas = c.execute("""select rol, contenido, creado_en from asistente_mensajes
                              where conversacion = %s order by id""", (conversacion,)).fetchall()
    return filas


def bloques_vigentes(contenido: list[dict]) -> list[dict]:
    """Quita thinking/tool_use que quedan antes del último bloque `fallback` (los produjo el modelo
    que rechazó la petición; la API pide no reenviarlos). Sin fallback, devuelve todo igual."""
    ultimo = max((i for i, b in enumerate(contenido) if b.get("type") == "fallback"), default=None)
    if ultimo is None:
        return contenido
    antes = [b for b in contenido[:ultimo]
             if b.get("type") not in _INTERNOS
             and not (b.get("type") == "server_tool_use"
                      and not any(x.get("tool_use_id") == b.get("id") for x in contenido))]
    return antes + contenido[ultimo:]


def canonico(contenido: list[dict]) -> list[dict]:
    """Mismo contenido con las claves ordenadas. `jsonb` reordena las claves al guardar; ordenándolas
    siempre, lo que se envía en el turno en curso y lo que se relee después es idéntico byte a byte."""
    return json.loads(json.dumps(contenido, sort_keys=True, ensure_ascii=False))


def mensaje_api(rol: str, contenido: list[dict]) -> dict | None:
    if rol == "assistant":
        contenido = bloques_vigentes(contenido)
        if not contenido:
            return None
    return {"role": rol, "content": canonico(contenido)}


def para_api(filas: list[dict]) -> list[dict]:
    """Mensajes listos para `messages=` (determinista: siempre el mismo resultado para el mismo historial)."""
    return [m for f in filas if (m := mensaje_api(f["rol"], f["contenido"])) is not None]


def tool_use_pendientes(filas: list[dict]) -> list[str]:
    """ids de tool_use del último mensaje del asistente que no tienen tool_result detrás
    (pasa si se cortó la conexión a mitad de una herramienta)."""
    if not filas or filas[-1]["rol"] != "assistant":
        return []
    return [b["id"] for b in bloques_vigentes(filas[-1]["contenido"]) if b.get("type") == "tool_use"]


def reparar(conversacion: uuid.UUID, filas: list[dict]) -> list[dict]:
    """Si quedó un tool_use colgado, AÑADE un tool_result de error (no edita nada)."""
    pendientes = tool_use_pendientes(filas)
    if not pendientes:
        return filas
    contenido = [{"type": "tool_result", "tool_use_id": i, "is_error": True,
                  "content": "La ejecución se interrumpió antes de terminar."} for i in pendientes]
    guardar(conversacion, "user", contenido)
    return filas + [{"rol": "user", "contenido": contenido, "creado_en": dt.datetime.now(ZONA)}]


def a_texto(filas: list[dict]) -> list[dict]:
    """Vista legible para GET /api/asistente/{conversacion}: solo lo que se ve en el chat."""
    salida = []
    for f in filas:
        bloques = f["contenido"]
        if f["rol"] == "assistant":
            bloques = bloques_vigentes(bloques)
        textos = [b.get("text", "") for b in bloques
                  if b.get("type") == "text" and not b.get("text", "").startswith(PREFIJO_CONTEXTO)]
        foto = any(b.get("type") == "image" for b in bloques)
        texto = "".join(textos) if f["rol"] == "assistant" else "\n".join(textos)
        if not texto.strip() and not foto:
            continue          # resultados de herramientas, turnos solo con tool_use...
        item = {"rol": f["rol"], "texto": texto, "creado_en": f["creado_en"].isoformat()}
        if foto:
            item["foto"] = True
        salida.append(item)
    return salida


def contenido_a_dict(bloques) -> list[dict]:
    """content de la respuesta del SDK → lista de dicts tal cual el formato de la API."""
    salida = []
    for b in bloques:
        if isinstance(b, dict):
            salida.append(b)
        else:
            salida.append(json.loads(b.to_json()))
    return salida
