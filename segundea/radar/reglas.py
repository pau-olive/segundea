"""Lógica pura del radar (sin red ni base): transiciones de estado, cadencia de revisión
y parecido entre anuncios para detectar republicados. Es lo que cubren las pruebas."""
import difflib
import random
import re
import unicodedata
from datetime import datetime, timedelta

# Estados en los que el anuncio se sigue revisando
SEGUIDOS = ("activo", "reservado", "desaparecido")


def transiciones(estado: str, precio_antes, precio: float, reservado: bool, vendido: bool = False):
    """Compara lo guardado con lo visto vivo. Devuelve (estado_nuevo, eventos) con
    eventos = [(tipo_historial, antes, despues), ...]."""
    eventos = []
    if vendido:
        if estado != "vendido":
            eventos.append(("vendido", {"estado": estado, "precio": _num(precio_antes)}, {"precio": precio}))
        return "vendido", eventos
    if estado in ("desaparecido", "republicado", "vendido"):
        eventos.append(("reaparecido", {"estado": estado}, {"precio": precio}))
        base = "activo"
    else:
        base = estado
    if precio_antes is not None and abs(float(precio_antes) - float(precio)) >= 0.01:
        eventos.append(("precio", {"precio": _num(precio_antes)}, {"precio": precio}))
    if base == "descartado":            # lo descartó otro módulo: se registra lo que pasa pero no se toca
        return "descartado", eventos
    if reservado and base != "reservado":
        eventos.append(("reservado", {"estado": base}, {"estado": "reservado"}))
    elif not reservado and base == "reservado":
        eventos.append(("desreservado", {"estado": "reservado"}, {"estado": "activo"}))
    return ("reservado" if reservado else "activo"), eventos


def _num(x):
    return None if x is None else float(x)


def intervalo(estado: str, publicado_en: datetime | None, ahora: datetime, con_oportunidad: bool = False,
              irrelevante: bool = False, azar: bool = True, sin_ficha: bool = False) -> timedelta:
    """Cada cuánto revisar un anuncio vivo. 13/11: con ~11.500 seguidos (barrido) el presupuesto de peticiones no
    da para 1–3 h; las oportunidades mandan (15 min) y el resto se ajusta a lo que cabe en el limitador:
    oportunidad/negociación → 15 min · reservado → 1 h · < 1 día → 2 h · < 3 días → 3 h · < 7 días → 5 h
    · < 30 días → 8 h · resto 12 h · irrelevante (normalizado sin ficha) → 12 h · > 30 días y sin ficha → 24 h.
    ±10 % de azar."""
    edad = (ahora - publicado_en) if publicado_en else timedelta(days=10)
    if con_oportunidad:
        horas = 0.25
    elif sin_ficha and edad > timedelta(days=30):
        horas = 24
    elif irrelevante:
        horas = 12
    elif estado == "reservado":
        horas = 1
    else:
        if edad < timedelta(days=1):
            horas = 2
        elif edad < timedelta(days=3):
            horas = 3
        elif edad < timedelta(days=7):
            horas = 5
        elif edad < timedelta(days=30):
            horas = 8
        else:
            horas = 12
    seg = horas * 3600
    if azar:
        seg *= random.uniform(0.9, 1.1)
    return timedelta(seconds=seg)


# ───────────── Republicados ─────────────
MAX_HAMMING = 6          # de 64 bits del phash
MIN_TITULO = 0.85        # ratio difflib de títulos normalizados
VENTANA = timedelta(days=30)


def normalizar_titulo(t: str | None) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def parecido_titulo(a: str | None, b: str | None) -> float:
    a, b = normalizar_titulo(a), normalizar_titulo(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def distancia_hash(a: str | None, b: str | None) -> int | None:
    if not a or not b or len(a) != len(b):
        return None
    try:
        return bin(int(a, 16) ^ int(b, 16)).count("1")
    except ValueError:
        return None


def motivo_republicado(viejo: dict, nuevo: dict) -> tuple[str, float] | None:
    """¿Es `nuevo` el mismo artículo que `viejo` (que ha desaparecido) vuelto a publicar?
    Devuelve (motivo, puntuación) o None. Exige mismo vendedor, que el nuevo sea posterior y que
    aparezca dentro de los 30 días alrededor del fin del viejo. Foto casi igual basta; con solo
    el título casi igual además el precio debe ser parecido y el nuevo no puede ser anterior al
    fin del viejo en más de 2 días (para no confundir tiendas con varias unidades a la vez)."""
    if not viejo.get("vendedor_id") or viejo.get("vendedor_id") != nuevo.get("vendedor_id"):
        return None
    if viejo.get("id") == nuevo.get("id"):
        return None
    fin = viejo.get("fin_en") or viejo.get("ultima_vez")
    alta = nuevo.get("publicado_en") or nuevo.get("primera_vez")
    if fin is None or alta is None:
        return None
    if viejo.get("publicado_en") and alta <= viejo["publicado_en"]:
        return None
    if abs(alta - fin) > VENTANA:
        return None
    d = distancia_hash(viejo.get("foto_hash"), nuevo.get("foto_hash"))
    if d is not None and d <= MAX_HAMMING:
        return "foto", 2.0 - d / 64
    r = parecido_titulo(viejo.get("titulo"), nuevo.get("titulo"))
    if r >= MIN_TITULO:
        pv, pn = float(viejo.get("precio") or 0), float(nuevo.get("precio") or 0)
        if pv > 0 and not (0.6 * pv <= pn <= 1.3 * pv):
            return None
        if alta < fin - timedelta(days=2):
            return None
        return "titulo", r
    return None
