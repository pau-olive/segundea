"""Auth Bearer de un solo usuario (Pau). El token sale de config.API_TOKEN (SEGUNDEA_TOKEN).
Sin token configurado la API rechaza todo: nunca queda abierta por error.

Va como middleware ASGI (no como dependencia) para que cubra TODO /api: también el router del
asistente, rutas que no existen y cuerpos mal formados (si no, un JSON roto daría 422 antes que 401)."""
import hmac

from .. import config
from .comun import ErrorApi, RespuestaJSON

LIBRES = {"/api/salud", "/api/entrar"}
# Actualizaciones de la app (expo-updates no manda token): solo ficheros ya publicados, ver rutas/app_updates.py
LIBRES_PREFIJOS = ("/api/app/",)


def comprobar(cabecera: str) -> ErrorApi | None:
    esperado = config.API_TOKEN or ""
    if not esperado.strip():
        return ErrorApi(503, "La API no tiene token configurado (SEGUNDEA_TOKEN): se rechaza todo por seguridad")
    tipo, _, recibido = (cabecera or "").partition(" ")
    if tipo.lower() != "bearer" or not recibido.strip():
        return ErrorApi(401, "Falta la cabecera Authorization: Bearer <token>")
    # comparación en tiempo constante (sobre bytes para admitir cualquier carácter)
    if not hmac.compare_digest(recibido.strip().encode("utf-8"), esperado.encode("utf-8")):
        return ErrorApi(401, "Token no válido")
    return None


def necesita_token(metodo: str, ruta: str) -> bool:
    if metodo == "OPTIONS":            # preflight CORS (lo contesta el middleware de CORS)
        return False
    ruta = ruta.rstrip("/") or "/"
    if ruta.startswith(LIBRES_PREFIJOS):
        return False
    return (ruta == "/api" or ruta.startswith("/api/")) and ruta not in LIBRES


class MiddlewareToken:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and necesita_token(scope["method"], scope["path"]):
            cab = next((v.decode("latin-1") for k, v in scope["headers"] if k == b"authorization"), "")
            e = comprobar(cab)
            if e is not None:
                cabeceras = {"WWW-Authenticate": "Bearer"} if e.status == 401 else None
                resp = RespuestaJSON({"error": e.error}, status_code=e.status, headers=cabeceras)
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)
