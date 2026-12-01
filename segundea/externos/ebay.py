"""eBay España, anuncios vendidos (búsqueda con LH_Sold=1&LH_Complete=1).

DESACTIVADO (ajuste `externos_ebay_activo` = false). Probado desde el servidor de casa el 8/11/2026:
  - https://www.ebay.es/sch/i.html?_nkw=ps5+digital&LH_Sold=1&LH_Complete=1 → HTTP 403, `server: AkamaiGHost`,
    página «Error Page | eBay» de 1.738 bytes. La portada https://www.ebay.es/ también da 403 (Akamai Bot
    Manager, cookies bm_s/bm_so): bloquea cualquier cliente que no ejecute su JavaScript.
  - robots.txt de ebay.es: `Disallow: /sch/i.html` para `User-agent: *`.
No se intenta saltar la protección. La vía limpia sería la API oficial de eBay: la Browse API (gratuita
con clave de developer.ebay.com) solo da anuncios ACTIVOS; los vendidos están en la Marketplace
Insights API, que requiere aprobación de eBay. Si se consigue, se implementa aquí y se activa el ajuste.

El parser de abajo lee el HTML clásico de resultados (`s-item`) y el nuevo (`s-card`). No se ha podido
probar contra una respuesta real por el bloqueo; está cubierto con un HTML mínimo en los tests.
"""
import re
from datetime import datetime
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo
from .comun import pedir, precio_es, sin_etiquetas

MADRID = ZoneInfo("Europe/Madrid")
MESES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8,
         "sep": 9, "sept": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12}


def url_busqueda(texto: str) -> str:
    # LH_PrefLoc=1: solo artículos en España
    return (f"https://www.ebay.es/sch/i.html?_nkw={quote_plus(texto)}"
            "&LH_Sold=1&LH_Complete=1&LH_PrefLoc=1&_ipg=60&_sop=13")


def fecha_vendido(texto: str) -> datetime | None:
    """'Vendido  3 nov 2026' / 'Vendido el 3 nov. 2026' → datetime (Madrid, 12:00)."""
    m = re.search(r"vendid[oa]\s+(?:el\s+)?(\d{1,2})\s+([a-z]{3,4})\.?\s+(\d{4})", texto.lower())
    if not m or m.group(2) not in MESES:
        return None
    return datetime(int(m.group(3)), MESES[m.group(2)], int(m.group(1)), 12, tzinfo=MADRID)


def parsear(html: str) -> list[dict]:
    """Resultados vendidos → [{"titulo","precio","fecha","url","item_id"}]."""
    salida = []
    bloques = re.findall(r'<li[^>]*class="[^"]*\bs-(?:item|card)\b[^"]*"[^>]*>(.*?)</li>', html, re.S)
    for b in bloques:
        tit = re.search(r'<(div|span|h3)[^>]*class="[^"]*s-(?:item|card)__title[^"]*"[^>]*>(.*?)</\1>', b, re.S)
        pre = re.search(r'class="[^"]*s-(?:item|card)__price[^"]*"[^>]*>(.*?)</span>', b, re.S)
        url = re.search(r'href="(https://www\.ebay\.es/itm/(\d+)[^"]*)"', b)
        if not (tit and pre and url):
            continue
        titulo = re.sub(r"^(Nuevo anuncio|New listing)\s*", "", sin_etiquetas(tit.group(2)), flags=re.I)
        if titulo.lower().startswith("compra en ebay"):
            continue   # tarjeta fantasma que eBay pone la primera
        texto_precio = sin_etiquetas(pre.group(1))
        if " a " in texto_precio:
            continue   # rango de precios (variaciones): no es un precio final
        precio = precio_es(texto_precio)
        if precio is None:
            continue
        salida.append({"titulo": titulo, "precio": precio, "fecha": fecha_vendido(sin_etiquetas(b)),
                       "url": url.group(1).split("?")[0], "item_id": url.group(2)})
    return salida


def buscar(ficha: dict) -> list[dict]:
    """Vendidos en eBay para el nombre de la ficha. Puede lanzar Bloqueado/Pausado."""
    r = pedir("ebay", url_busqueda(ficha["nombre"]), minutos_freno=720)
    return parsear(r.text) if r is not None else []
