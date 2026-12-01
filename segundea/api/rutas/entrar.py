"""Entrar con usuario y contraseña: si son correctos devuelve el token Bearer (SEGUNDEA_TOKEN).
Usuario y contraseña salen del .env (SEGUNDEA_USUARIO / SEGUNDEA_CLAVE). Contra fuerza bruta:
tras 5 fallos seguidos desde la misma IP se bloquea 15 minutos."""
import hmac
import os
import time

from fastapi import APIRouter, Request
from pydantic import BaseModel

from ... import config
from ..comun import ErrorApi, ok

router = APIRouter()
_fallos: dict[str, list[float]] = {}
MAX_FALLOS, VENTANA = 5, 15 * 60


class Credenciales(BaseModel):
    usuario: str = ""
    clave: str = ""


def _igual(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def _ip(req: Request) -> str:
    return (req.headers.get("x-real-ip") or req.headers.get("x-forwarded-for", "").split(",")[0].strip()
            or (req.client.host if req.client else "?"))


@router.post("/api/entrar")
def entrar(datos: Credenciales, req: Request):
    usuario_ok, clave_ok = os.environ.get("SEGUNDEA_USUARIO", ""), os.environ.get("SEGUNDEA_CLAVE", "")
    if not usuario_ok or not clave_ok or not (config.API_TOKEN or "").strip():
        raise ErrorApi(503, "El servidor no tiene usuario y contraseña configurados")
    ip, ahora = _ip(req), time.time()
    recientes = [t for t in _fallos.get(ip, []) if ahora - t < VENTANA]
    if len(recientes) >= MAX_FALLOS:
        minutos = int((VENTANA - (ahora - recientes[0])) // 60) + 1
        raise ErrorApi(429, f"Demasiados intentos. Prueba otra vez en {minutos} min.")
    if _igual(datos.usuario.strip().lower(), usuario_ok.strip().lower()) and _igual(datos.clave, clave_ok):
        _fallos.pop(ip, None)
        return ok({"token": config.API_TOKEN, "usuario": usuario_ok})
    recientes.append(ahora)
    _fallos[ip] = recientes
    time.sleep(1)
    raise ErrorApi(401, "Usuario o contraseña incorrectos")
