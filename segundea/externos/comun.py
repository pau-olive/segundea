"""Piezas comunes de las fuentes externas: petición HTTP con turno del limitador, detección de bloqueo
y lectura de precios en formato español."""
import re
import httpx
from ..limitador import esperar_turno, frenar

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/130.0 Safari/537.36")
CABECERAS = {"User-Agent": UA, "Accept-Language": "es-ES,es;q=0.9",
             "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}

# Señales de que la web nos está parando (no se intenta saltar: se frena la fuente y se sigue sin ella)
_SENALES_BLOQUEO = ("captcha", "cf-chl", "just a moment", "pardon our interruption",
                    "access denied", "sorry, this page is not available")


class Bloqueado(Exception):
    """La fuente ha respondido con bloqueo (403/429/captcha). Ya se ha frenado en el limitador."""


def pedir(fuente: str, url: str, minutos_freno: int = 360, timeout: float = 30) -> httpx.Response | None:
    """GET con turno en el limitador. Devuelve la respuesta (200), None si es 404,
    y lanza Bloqueado (tras `frenar`) si la web bloquea. Puede lanzar limitador.Pausado."""
    esperar_turno(fuente)
    r = httpx.get(url, headers=CABECERAS, follow_redirects=True, timeout=timeout)
    if r.status_code == 404:
        return None
    cuerpo = r.text[:3000].lower() if r.status_code != 200 else ""
    if r.status_code in (403, 429, 503) or (r.status_code != 200 and any(s in cuerpo for s in _SENALES_BLOQUEO)):
        motivo = f"HTTP {r.status_code} en {url} ({r.headers.get('server', '?')}): {r.text[:80]!r}"
        frenar(fuente, minutos_freno, motivo)
        raise Bloqueado(motivo)
    if r.status_code == 200 and "captcha" in r.text[:5000].lower() and len(r.text) < 20000:
        motivo = f"captcha en {url}"
        frenar(fuente, minutos_freno, motivo)
        raise Bloqueado(motivo)
    r.raise_for_status()
    return r


def precio_es(texto: str) -> float | None:
    """'1.234,56 €' → 1234.56 · '271,00 €' → 271.0 · 'EUR 35,00' → 35.0"""
    m = re.search(r"(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?", texto.replace("\xa0", " "))
    if not m:
        return None
    entero = m.group(1).replace(".", "")
    return float(f"{entero}.{m.group(2) or '0'}")


def sin_etiquetas(html: str) -> str:
    t = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&#39;", "'").replace("&quot;", '"')
    return re.sub(r"\s+", " ", t).strip()


def slug(texto: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")
