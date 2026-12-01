"""Construye la aplicación FastAPI: auth, errores en español, CORS, rutas, asistente, latido y web."""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import salud as salud_mod
from .auth import MiddlewareToken
from .comun import ErrorApi, RespuestaJSON
from . import web
from .rutas import (app_updates, ajustes, asistente, avisos, contabilidad, cuentas, envios, mercado, negociaciones,
                    oportunidades, resumen,
                    salud, stock, tareas, venta, wallapop)

log = logging.getLogger("segundea.api")

LATIDO_SEG = 30

TEXTOS_HTTP = {400: "Petición incorrecta", 401: "No autorizado", 403: "Prohibido", 404: "No encontrado",
               405: "Método no permitido", 413: "Petición demasiado grande", 415: "Tipo de contenido no admitido",
               500: "Error interno"}

TIPOS_VALIDACION = {
    "missing": "falta", "int_parsing": "tiene que ser un número entero", "int_type": "tiene que ser un número entero",
    "float_parsing": "tiene que ser un número", "float_type": "tiene que ser un número",
    "bool_parsing": "tiene que ser true o false", "bool_type": "tiene que ser true o false",
    "string_type": "tiene que ser texto", "string_too_short": "es demasiado corto",
    "string_too_long": "es demasiado largo", "json_invalid": "JSON mal formado",
    "dict_type": "tiene que ser un objeto JSON", "model_attributes_type": "tiene que ser un objeto JSON",
    "list_type": "tiene que ser una lista", "uuid_parsing": "tiene que ser un UUID",
    "datetime_parsing": "tiene que ser una fecha ISO-8601", "datetime_from_date_parsing": "tiene que ser una fecha",
    "string_pattern_mismatch": "no tiene el formato esperado",
}


def _texto_validacion(err: dict) -> str:
    donde = ".".join(str(x) for x in err.get("loc", ()) if x not in ("body", "query", "path"))
    t, ctx = err.get("type", ""), err.get("ctx") or {}
    if t == "literal_error":
        que = f"tiene que ser uno de: {ctx.get('expected', '')}"
    elif t in ("greater_than", "greater_than_equal", "less_than", "less_than_equal"):
        signo = {"greater_than": ">", "greater_than_equal": "≥", "less_than": "<", "less_than_equal": "≤"}[t]
        lim = next(iter(ctx.values()), "")
        que = f"tiene que ser {signo} {lim}"
    elif t == "value_error":
        que = str(ctx.get("error") or err.get("msg", "")).removeprefix("Value error, ")
    else:
        que = TIPOS_VALIDACION.get(t, err.get("msg", "no es válido"))
    return f"«{donde}» {que}" if donde else que


def _manejadores(app: FastAPI) -> None:
    @app.exception_handler(ErrorApi)
    async def error_api(_r: Request, e: ErrorApi):
        return RespuestaJSON({"error": e.error, **e.extra}, status_code=e.status)

    @app.exception_handler(StarletteHTTPException)
    async def error_http(_r: Request, e: StarletteHTTPException):
        texto = e.detail if isinstance(e.detail, str) and e.detail not in ("Not Found", "Method Not Allowed") \
            else TEXTOS_HTTP.get(e.status_code, "Error")
        return RespuestaJSON({"error": texto}, status_code=e.status_code, headers=getattr(e, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def error_validacion(_r: Request, e: RequestValidationError):
        errores = e.errors()
        return RespuestaJSON({"error": "Datos no válidos: " + "; ".join(_texto_validacion(x) for x in errores[:5])},
                             status_code=422)

    @app.exception_handler(Exception)
    async def error_interno(r: Request, e: Exception):
        log.exception("error en %s %s", r.method, r.url.path)
        return RespuestaJSON({"error": f"Error interno: {type(e).__name__}"}, status_code=500)


async def _latir(cada: float) -> None:
    """latido('api') periódico; nunca muere por un fallo puntual de la base."""
    while True:
        try:
            await asyncio.to_thread(salud_mod.latido, "api")
        except Exception as e:  # noqa: BLE001
            log.warning("latido de la API falló: %s", e)
            try:
                await asyncio.to_thread(salud_mod.fallo, "api", e)
            except Exception:  # noqa: BLE001
                pass
        await asyncio.sleep(cada)


def crear_app(latido_seg: float = LATIDO_SEG) -> FastAPI:
    @asynccontextmanager
    async def vida(_app: FastAPI):
        tarea = asyncio.create_task(_latir(latido_seg))
        try:
            yield
        finally:
            tarea.cancel()

    app = FastAPI(title="Segundea", version="1.0", lifespan=vida, default_response_class=RespuestaJSON,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    _manejadores(app)
    # El token se comprueba dentro; CORS va por fuera para que también los 401 lleven cabeceras CORS.
    app.add_middleware(MiddlewareToken)
    # CORS abierto para la app móvil / navegadores; el token sigue siendo obligatorio.
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
                       expose_headers=["Content-Type"], max_age=600)

    for m in (salud, resumen, oportunidades, mercado, tareas, negociaciones, stock, venta, envios, cuentas, ajustes,
              avisos, contabilidad, app_updates, wallapop):
        app.include_router(m.router)
    from .rutas import atencion as rutas_atencion; app.include_router(rutas_atencion.router)  # noqa: E702 — chats de venta
    from .rutas import entrar as rutas_entrar; app.include_router(rutas_entrar.router)  # noqa: E702 — usuario y contraseña
    from .rutas import correcciones as rutas_corr; app.include_router(rutas_corr.router)  # noqa: E702 — correcciones de Pau

    r, motivo = asistente.router_del_asistente()
    if r is not None:
        app.include_router(r, prefix=asistente.prefijo_para(r))
        app.state.asistente = "montado"
    else:
        log.warning(motivo)
        app.include_router(asistente.rutas_reserva(motivo))
        app.state.asistente = motivo

    app.include_router(web.router)     # al final: todo lo que no es /api va a la web
    return app
