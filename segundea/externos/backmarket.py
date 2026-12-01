"""Back Market España: precio de reacondicionado (techo de precio) por modelo, capacidad y estado.

Qué funciona y qué no (probado desde el servidor de casa el 8/11/2026):
  - /es-es/search, /es-es/p/<modelo>, /es-es/p/<producto>/<uuid> y /es-es/l/... → HTTP 403 de Cloudflare
    ("Sorry, this page is not available."). Además /search está en Disallow del robots.txt. No se usan.
  - /sitemap_price_guides.xml y /es-es/price-guide/<modelo> → 200 y permitidos por robots.txt.
    La guía trae una tabla «Almacenamiento de N GB × Bronce / Buen estado / Estado excelente» con el
    precio «desde». Es lo que usamos. Solo hay guías para ~64 móviles (iPhone, Galaxy, Pixel, Xiaomi...):
    consolas y Lego no tienen fuente en Back Market.

Grados: Estado excelente (FLAWLESS) → A · Buen estado (VERY_GOOD) → B · Bronce/Correcto (ECO) → C.
Es precio de tienda con garantía: sirve como techo, no como precio de venta en Wallapop.
"""
import re
import time
from .comun import pedir, precio_es, sin_etiquetas, slug

BASE = "https://www.backmarket.es"
GRADO = {"FLAWLESS": "A", "VERY_GOOD": "B", "ECO": "C"}
_guias: tuple[float, list[str]] | None = None    # (cuándo, slugs) — se baja una vez al día por proceso


def guias() -> list[str]:
    """Slugs de las guías de precio ('iphone-13', 'galaxy-s22-5g', ...)."""
    global _guias
    if _guias and time.time() - _guias[0] < 86400:
        return _guias[1]
    r = pedir("backmarket", f"{BASE}/sitemap_price_guides.xml")
    slugs = re.findall(r"<loc>[^<]*/price-guide/([^<]+?)</loc>", r.text if r else "")
    _guias = (time.time(), slugs)
    return slugs


def guia_para(ficha: dict, slugs: list[str]) -> str | None:
    """Elige la guía del modelo de la ficha. Prueba modelo, 'marca modelo' y el nombre; exige coincidencia
    exacta del slug (iphone-13 ≠ iphone-13-pro)."""
    candidatos = [slug(ficha.get("modelo") or ""), slug(f"{ficha.get('marca') or ''} {ficha.get('modelo') or ''}"),
                  slug(re.sub(r"\b\d+\s*(gb|tb)\b", "", ficha.get("nombre") or "", flags=re.I))]
    # la clave tipo 'moviles|apple|iphone-13|128gb' también da el modelo
    partes = (ficha.get("clave") or "").split("|")
    if len(partes) >= 3:
        candidatos.append(slug(partes[2]))
    for c in candidatos:
        if c and c in slugs:
            return c
        # Back Market a veces quita la marca: 'samsung-galaxy-s22-5g' → 'galaxy-s22-5g'
        for s in slugs:
            if c.endswith("-" + s) and len(s) > 6:
                return s
    return None


def parsear_guia(html: str, modelo_legible: str) -> list[dict]:
    """Tabla de la guía → [{"titulo","capacidad","estado","grado","precio","url"}]."""
    filas, capacidad = [], None
    for cab, cuerpo in re.findall(r'<td[^>]*headers="(storage|ECO|VERY_GOOD|FLAWLESS)"[^>]*>(.*?)</td>', html, re.S):
        if cab == "storage":
            m = re.search(r"(\d+)\s*(GB|TB)", sin_etiquetas(cuerpo), re.I)
            capacidad = f"{m.group(1)} {m.group(2).upper()}" if m else sin_etiquetas(cuerpo)
            continue
        texto = sin_etiquetas(cuerpo)
        m = re.search(r"\d[\d.]*,\d{2}\s*€", texto)
        if not m or capacidad is None:
            continue   # celda sin stock
        href = re.search(r'href="([^"]+)"', cuerpo)
        etiqueta = re.match(r'\s*<span[^>]*>([^<]*)</span>', cuerpo)
        filas.append({
            "titulo": f"{modelo_legible} {capacidad}",
            "capacidad": capacidad,
            "estado": (etiqueta.group(1).strip() if etiqueta else cab),
            "grado": GRADO[cab],
            "precio": precio_es(m.group(0)),
            "url": (BASE + href.group(1)) if href and href.group(1).startswith("/") else (href.group(1) if href else None),
        })
    return filas


def buscar(ficha: dict) -> list[dict]:
    """Resultados de Back Market para la ficha (todas las capacidades del modelo; el emparejado decide
    a qué ficha va cada una). [] si no hay guía para ese modelo. Puede lanzar Bloqueado/Pausado."""
    s = guia_para(ficha, guias())
    if not s:
        return []
    r = pedir("backmarket", f"{BASE}/es-es/price-guide/{s}")
    if r is None:
        return []
    legible = " ".join(p.capitalize() if not p[0].isdigit() else p for p in s.split("-")).replace("Iphone", "iPhone")
    filas = parsear_guia(r.text, legible)
    for f in filas:
        f["guia"] = s
    return filas
