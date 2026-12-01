"""Piezas compartidas por todas las rutas de la API: respuesta JSON, errores, módulos opcionales
y fragmentos SQL repetidos (anuncio corto, foto, distancia)."""
import datetime as dt
import importlib
import json
import uuid
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi.responses import JSONResponse

MADRID = ZoneInfo("Europe/Madrid")


def _por_defecto(o):
    if isinstance(o, Decimal):
        f = float(o)
        return int(f) if f.is_integer() and abs(f) < 2**53 else f
    if isinstance(o, dt.datetime):
        if o.tzinfo is None:
            o = o.replace(tzinfo=dt.timezone.utc)
        return o.astimezone(MADRID).isoformat()
    if isinstance(o, dt.date):
        return o.isoformat()
    if isinstance(o, uuid.UUID):
        return str(o)
    if isinstance(o, (set, tuple)):
        return list(o)
    raise TypeError(f"no sé convertir {type(o).__name__} a JSON")


class RespuestaJSON(JSONResponse):
    """JSON con Decimal → número, fechas ISO-8601 en hora de España y acentos sin escapar."""

    def render(self, content) -> bytes:
        return json.dumps(content, default=_por_defecto, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def ok(datos, status: int = 200) -> RespuestaJSON:
    return RespuestaJSON(datos, status_code=status)


class ErrorApi(Exception):
    """Error con código HTTP y texto en español. `extra` se añade al cuerpo (p. ej. reintentar_en_seg)."""

    def __init__(self, status: int, error: str, **extra):
        super().__init__(error)
        self.status = status
        self.error = error
        self.extra = extra


def no_encontrado(que: str) -> ErrorApi:
    return ErrorApi(404, f"{que} no existe")


def modulo(nombre: str, *atributos: str):
    """Importa segundea.<nombre> (lo escribe otro agente). Si no existe o le falta algo → 503 claro.
    Devuelve el módulo, o el atributo si se pide uno, o una tupla si se piden varios."""
    try:
        m = importlib.import_module(f"segundea.{nombre}")
    except ImportError as e:
        raise ErrorApi(503, f"El módulo «{nombre}» aún no está disponible ({e})") from e
    faltan = [a for a in atributos if not hasattr(m, a)]
    if faltan:
        raise ErrorApi(503, f"El módulo «{nombre}» aún no tiene {', '.join(faltan)}")
    if not atributos:
        return m
    vals = tuple(getattr(m, a) for a in atributos)
    return vals[0] if len(vals) == 1 else vals


def lista_param(valor: str | None, permitidos: set[str], nombre: str) -> list[str] | None:
    """'a,b' → ['a','b'] validando contra `permitidos`. None/'' → None."""
    if valor is None or not valor.strip():
        return None
    items = [v.strip() for v in valor.split(",") if v.strip()]
    malos = [v for v in items if v not in permitidos]
    if malos:
        raise ErrorApi(422, f"Valor no válido en «{nombre}»: {', '.join(malos)}. "
                            f"Permitidos: {', '.join(sorted(permitidos))}")
    return items


def zona(c) -> dict:
    r = c.execute("select valor from ajustes where clave='zona'").fetchone()
    z = (r or {}).get("valor") or {}
    return {"lat": float(z.get("lat", 41.3874)), "lon": float(z.get("lon", 2.1686)),
            "radio_km_mano": float(z.get("radio_km_mano", 30))}


# Distancia (km, haversine) del anuncio `a` a la zona de Pau; parámetros: lat, lat, lon.
SQL_DISTANCIA = """(case when a.lat is null or a.lon is null then null else
  2 * 6371 * asin(sqrt(power(sin(radians(a.lat - %(z_lat)s) / 2), 2)
    + cos(radians(%(z_lat)s)) * cos(radians(a.lat)) * power(sin(radians(a.lon - %(z_lon)s) / 2), 2))) end)"""

SQL_FOTO = "(a.imagenes->>0)"

# "Anuncio corto" del contrato: id, titulo, precio, foto, url, estado, grado, ciudad, publicado_en
SQL_ANUNCIO_CORTO = f"""a.id, a.titulo, a.precio, {SQL_FOTO} as foto, a.url, a.estado, a.grado, a.ciudad,
  a.publicado_en"""

# Anuncio completo (sin `raw`, que es enorme y no le sirve a la interfaz)
SQL_ANUNCIO = """a.id, a.plataforma, a.item_id, a.nicho, a.busqueda_id, a.titulo, a.descripcion, a.precio, a.moneda,
  a.precio_inicial, a.categoria_id, a.vendedor_id, a.ciudad, a.cp, a.region, a.lat, a.lon, a.envio, a.condicion,
  a.atributos, a.imagenes, (a.imagenes->>0) as foto, a.url, a.publicado_en, a.modificado_en, a.primera_vez,
  a.ultima_vez, a.ultima_revision, a.estado, a.fin_en, a.vistas, a.favoritos, a.conversaciones, a.republicado_de,
  a.ficha_id, a.grado, a.extras, a.problemas, a.arreglable, a.conf_norm, a.normalizado_por, a.normalizado_en"""


def anuncio(c, anuncio_id: str) -> dict | None:
    return c.execute(f"select {SQL_ANUNCIO}, f.nombre as ficha_nombre from anuncios a "
                     f"left join fichas f on f.id = a.ficha_id where a.id = %s", (anuncio_id,)).fetchone()


def mes_madrid(texto: str | None) -> dt.date:
    """'2026-11' → date(2026,11,1). None → mes actual en España."""
    if not texto:
        hoy = dt.datetime.now(MADRID).date()
        return hoy.replace(day=1)
    try:
        a, m = texto.split("-")
        return dt.date(int(a), int(m), 1)
    except (ValueError, TypeError):
        raise ErrorApi(422, f"Mes no válido «{texto}»: usa el formato AAAA-MM, p. ej. 2026-11")


def mas_meses(d: dt.date, n: int) -> dt.date:
    t = d.year * 12 + d.month - 1 + n
    return dt.date(t // 12, t % 12 + 1, 1)
