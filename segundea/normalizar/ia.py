"""Segunda opinión con Claude Haiku para los anuncios dudosos (conf baja).

APAGADO por defecto: solo actúa si `ajustes.ia_activa = true` y hay `ANTHROPIC_API_KEY`.
Salida estructurada (JSON schema) → se valida y se convierte en ficha con el mismo formato de clave
que las reglas. Cualquier error de la API ⇒ se queda lo de las reglas (nunca rompe el lote)."""
import json
import logging
import re
import time

from .. import config
from . import catalogo

log = logging.getLogger("segundea.normalizar.ia")

MAX_POR_HORA = 300          # tope de llamadas por proceso (coste: Haiku ≈ 0,0002 € por anuncio)
_llamadas: list[float] = []

PROBLEMAS_VALIDOS = ["no_enciende", "para_piezas", "pantalla_rota", "icloud", "mojado", "sin_probar", "averia", "no_es_producto"]

_NUM_O_NULO = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
_BOOL_O_NULO = {"anyOf": [{"type": "boolean"}, {"type": "null"}]}
_TXT_O_NULO = {"anyOf": [{"type": "string"}, {"type": "null"}]}

ESQUEMA = {
    "type": "object",
    "properties": {
        "es_producto": {"type": "boolean"},
        "nicho": {"type": "string", "enum": ["consolas", "moviles", "lego", "otro"]},
        "marca": _TXT_O_NULO,
        "modelo": _TXT_O_NULO,
        "variante": _TXT_O_NULO,
        "nombre": _TXT_O_NULO,
        "grado": {"anyOf": [{"type": "string", "enum": ["A", "B", "C", "D"]}, {"type": "null"}]},
        "problemas": {"type": "array", "items": {"type": "string", "enum": PROBLEMAS_VALIDOS}},
        "extras": {
            "type": "object",
            "properties": {"mandos": _NUM_O_NULO, "juegos": _NUM_O_NULO, "caja": _BOOL_O_NULO, "bateria": _NUM_O_NULO,
                           "almacenamiento_gb": _NUM_O_NULO, "factura": _BOOL_O_NULO, "garantia": _BOOL_O_NULO},
            "required": ["mandos", "juegos", "caja", "bateria", "almacenamiento_gb", "factura", "garantia"],
            "additionalProperties": False,
        },
        "confianza": {"type": "number"},
    },
    "required": ["es_producto", "nicho", "marca", "modelo", "variante", "nombre", "grado", "problemas", "extras", "confianza"],
    "additionalProperties": False,
}

SISTEMA = """Eres el lector de anuncios de segunda mano (Wallapop, España) de un revendedor.
Para cada anuncio dices qué producto concreto se vende, en qué estado y qué problemas tiene.

Productos del catálogo y formato (minúsculas, guiones):
- consolas: marca sony|nintendo|microsoft|valve. modelo/variante, p. ej. ps5/estandar, ps5/digital, ps5/slim, ps5/slim-digital, ps5/pro,
  ps4/normal|slim|pro, switch/v1|v2|lite|oled, switch-2/estandar, xbox-series-s/512gb|1tb, xbox-series-x/estandar|digital,
  steam-deck/lcd-256gb|oled-512gb..., dualsense/estandar, dualsense-edge/estandar, dualshock-4/estandar, joy-con/par|suelto,
  pro-controller/switch|switch-2, mando-xbox/series, 3ds|2ds con normal|xl|new|new-xl.
- moviles: apple iphone-13-pro, iphone-15-pro-max, iphone-16e... (variante = almacenamiento '128gb', '1tb' o null);
  samsung galaxy-s24-ultra, galaxy-s23-fe...; google pixel-8-pro...; apple ipad, ipad-air-m2-11, ipad-mini-6, ipad-pro-m4-13...
- lego: marca lego, modelo = número de set (4-6 cifras), variante null.
Si no es exactamente uno de estos productos (accesorio, funda, juego suelto, caja vacía, piezas, "busco/compro/cambio",
lote de cosas distintas, figura suelta, producto de otra marca), es_producto=false y problemas incluye "no_es_producto".
Un producto real fuera del catálogo (p. ej. Xbox One, Xiaomi): es_producto=false, nicho "otro", sin "no_es_producto".

grado: A = nuevo/precintado/como nuevo sin marcas; B = buen estado con uso normal; C = rayado/golpes/desgaste visible;
D = muy usado o con algún fallo. null si no aplica.
problemas (solo si el anuncio lo dice): no_enciende, para_piezas, pantalla_rota, icloud (bloqueo de cuenta), mojado,
sin_probar, averia (algo concreto no funciona), no_es_producto. "sin golpes", "libre de iCloud" NO son problemas.
extras: solo lo que diga el anuncio; null si no lo dice.
confianza: 0 a 1, lo seguro que estás de la identificación."""


def disponible() -> bool:
    if not config.ANTHROPIC_API_KEY:
        return False
    try:
        from ..db import ajuste
        return ajuste("ia_activa", False) is True
    except Exception:
        return False


def _cliente():
    import anthropic
    return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, max_retries=2, timeout=30.0)


def _hay_cupo() -> bool:
    ahora = time.monotonic()
    while _llamadas and ahora - _llamadas[0] > 3600:
        _llamadas.pop(0)
    return len(_llamadas) < MAX_POR_HORA


def preguntar(anuncio: dict, cliente=None) -> dict | None:
    """Llama a Haiku con salida estructurada. Devuelve el JSON validado o None."""
    import anthropic
    if not _hay_cupo():
        return None
    cliente = cliente or _cliente()
    tax = " > ".join(t.get("name", "") for t in (anuncio.get("tax") or []) if isinstance(t, dict))
    contenido = (f"Título: {anuncio.get('titulo')}\nPrecio: {anuncio.get('precio')} €\n"
                 f"Condición Wallapop: {anuncio.get('condicion') or 'no indicada'}\nCategoría: {tax or 'no indicada'}\n"
                 f"Búsqueda: {anuncio.get('nicho') or '-'}\nDescripción:\n{(anuncio.get('descripcion') or '')[:3000]}")
    _llamadas.append(time.monotonic())
    try:
        resp = cliente.messages.create(
            model=config.MODELO_LECTOR,
            max_tokens=1024,
            system=SISTEMA,
            messages=[{"role": "user", "content": contenido}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": ESQUEMA}},
        )
    except anthropic.RateLimitError as e:
        log.warning("IA: límite de peticiones (%s)", e)
        return None
    except anthropic.APIStatusError as e:
        log.warning("IA: error %s de la API: %s", e.status_code, e)
        return None
    except anthropic.APIConnectionError as e:
        log.warning("IA: sin conexión: %s", e)
        return None
    if resp.stop_reason in ("refusal", "max_tokens"):
        log.warning("IA: respuesta incompleta (%s)", resp.stop_reason)
        return None
    texto = next((b.text for b in resp.content if b.type == "text"), None)
    if not texto:
        return None
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError:
        return None
    return datos if _valido(datos) else None


def _slug(s: str | None) -> str | None:
    if not s:
        return None
    s = re.sub(r"[^a-z0-9-]+", "-", s.strip().lower()).strip("-")
    return s or None


def _valido(d: dict) -> bool:
    try:
        if not isinstance(d.get("es_producto"), bool) or d.get("nicho") not in ("consolas", "moviles", "lego", "otro"):
            return False
        if d.get("grado") not in (None, "A", "B", "C", "D"):
            return False
        if not all(p in PROBLEMAS_VALIDOS for p in d.get("problemas", [])):
            return False
        float(d.get("confianza", 0))
        if d["es_producto"]:
            if d["nicho"] == "otro" or not _slug(d.get("marca")) or not _slug(d.get("modelo")) or not d.get("nombre"):
                return False
            if d["nicho"] == "lego" and not re.fullmatch(r"\d{4,6}", str(d["modelo"])):
                return False
        return True
    except (TypeError, ValueError):
        return False


def revisar(anuncio: dict, reglas: dict, cliente=None) -> dict | None:
    """Combina la respuesta de la IA con lo de las reglas. None ⇒ quedarse con las reglas."""
    d = preguntar(anuncio, cliente)
    if d is None:
        return None
    from .nucleo import ficha_id
    r = {k: v for k, v in reglas.items() if k != "producto"}
    conf_ia = max(0.0, min(float(d["confianza"]), 1.0))
    excl = [p for p in reglas.get("problemas", []) if p != "no_es_producto"]
    probs = list(dict.fromkeys(excl + [p for p in d["problemas"] if p in PROBLEMAS_VALIDOS]))
    if d["es_producto"]:
        probs = [p for p in probs if p != "no_es_producto"]
        prod = catalogo.Producto(d["nicho"], _slug(d["marca"]), _slug(d["modelo"]),
                                 None if d["nicho"] == "lego" else _slug(d.get("variante")),
                                 str(d["nombre"])[:120], "ia")
        r.update(ficha_id=ficha_id(prod), clave=prod.clave, nombre=prod.nombre, nicho=prod.nicho,
                 grado=d["grado"] or reglas.get("grado") or "B")
        # los topes por texto (pieza no original, batería) valen también para lo que diga la IA
        from . import estado
        from .texto import limpiar
        tope, _ = estado.tope_grado(limpiar(f"{anuncio.get('titulo') or ''}\n{anuncio.get('descripcion') or ''}"))
        if tope:
            r["grado"] = estado.peor(r["grado"], tope)
        extras = dict(reglas.get("extras") or {})
        extras.update({k: v for k, v in d["extras"].items() if v is not None})
        r["extras"] = extras
    else:
        r.update(ficha_id=None, clave=None, nombre=None, nicho=None, grado=None, extras={}, arreglable=[])
    r["problemas"] = probs
    r["conf"] = round(conf_ia * 0.9, 2)       # la IA tampoco es infalible
    r["normalizado_por"] = "haiku"
    r["motivo"] = "ia"
    return r
