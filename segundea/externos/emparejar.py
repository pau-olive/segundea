"""Asigna un resultado externo (título) a una ficha y un grado.

Usa `segundea.normalizar.identificar` (agente normalizar). Mientras ese módulo no exista, cae en
`_respaldo_por_nombre`: emparejamiento simple por las palabras del nombre de la ficha.
RESPALDO PROVISIONAL: cuando `segundea.normalizar` esté integrado, se puede borrar `_respaldo_por_nombre`
y la rama `except ImportError`.
"""
import re
from ..db import conn
from .comun import slug


def asignar(texto: str, nicho: str | None = None, ficha_preferida: int | None = None) -> dict:
    """Devuelve {"ficha_id": int|None, "grado": str|None, "conf": float, "por": 'normalizar'|'respaldo'}."""
    try:
        from segundea.normalizar import identificar   # se importa aquí: lo escribe otro agente
    except ImportError:
        identificar = None
    if identificar is not None:
        try:
            r = identificar(texto, nicho) or {}
            return {"ficha_id": r.get("ficha_id"), "grado": r.get("grado"),
                    "conf": float(r.get("conf") or 0), "por": "normalizar",
                    "problemas": r.get("problemas") or []}
        except Exception:   # un fallo de normalizar no debe tumbar externos: seguimos con el respaldo
            pass
    return _respaldo_por_nombre(texto, nicho, ficha_preferida)


# ─────────── RESPALDO PROVISIONAL (borrar cuando exista segundea.normalizar) ───────────
_RUIDO = {"gb", "de", "la", "el", "con", "y", "the"}


def _fichas_respaldo(nicho: str | None) -> list[dict]:
    with conn() as c:
        if nicho:
            return c.execute("select id, nombre, nicho, modelo, variante from fichas where nicho=%s", (nicho,)).fetchall()
        return c.execute("select id, nombre, nicho, modelo, variante from fichas").fetchall()


def _palabras(texto: str) -> list[str]:
    # 'iPhone 13 128 GB' → ['iphone','13','128gb']  (une número + unidad)
    t = slug(texto).replace("-", " ")
    t = re.sub(r"\b(\d+)\s*(gb|tb)\b", r"\1\2", t)
    return [p for p in t.split() if p not in _RUIDO]


def _respaldo_por_nombre(texto: str, nicho: str | None, ficha_preferida: int | None) -> dict:
    palabras = set(_palabras(texto))
    fichas = _fichas_respaldo(nicho)
    mejor, mejor_n = None, 0
    for f in fichas:
        claves = _palabras(f["nombre"])
        if claves and all(k in palabras for k in claves):
            n = len(claves) + (0.5 if f["id"] == ficha_preferida else 0)
            if n > mejor_n:
                mejor, mejor_n = f["id"], n
    # 'iphone 13' no debe casar con 'iphone 13 pro' / 'mini' / 'max' si la ficha no lo dice
    if mejor is not None:
        nombre = next(f["nombre"] for f in fichas if f["id"] == mejor)
        extra = {"pro", "max", "mini", "plus", "ultra", "lite", "slim"} & (palabras - set(_palabras(nombre)))
        if extra:
            mejor = None
    return {"ficha_id": mejor, "grado": None, "conf": 0.5 if mejor else 0.0, "por": "respaldo", "problemas": []}
# ───────────────────────────── fin del respaldo ─────────────────────────────
