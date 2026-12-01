"""Cliente HTTP de Wallapop. Toda petición pasa por el limitador compartido."""
import time
from collections import Counter

import httpx

from .. import config, limitador

API = "https://api.wallapop.com/api/v3"
CABECERAS = {
    "X-DeviceOS": "0", "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Origin": "https://es.wallapop.com", "Referer": "https://es.wallapop.com/",
}
MINUTOS_FRENO = 30

# Peticiones hechas por este proceso (clave del limitador → nº), para las estadísticas del latido.
CONTADOR: Counter = Counter()

_cliente: httpx.Client | None = None


class ErrorWallapop(Exception):
    """Fallo tras agotar los reintentos (red, 5xx, respuesta rara)."""


class Frenado(ErrorWallapop):
    """Wallapop nos ha cortado (403/429/captcha); el limitador ya queda pausado."""


class NoExiste(Exception):
    """404: el anuncio ya no existe."""


def cliente() -> httpx.Client:
    global _cliente
    if _cliente is None:
        _cliente = httpx.Client(headers=CABECERAS, timeout=20, follow_redirects=True)
    return _cliente


def _parece_captcha(r: httpx.Response) -> bool:
    tipo = r.headers.get("content-type", "")
    if "json" in tipo:
        return False
    inicio = r.text[:2000].lower()
    return "captcha" in inicio or "<html" in inicio


def pedir(ruta: str, params: dict | None = None, intentos: int = 3, espera: float = 5):
    """GET a la API (JSON). 404 → NoExiste; 403/429/captcha → frena 30 min y lanza Frenado;
    5xx/red → reintenta con espera creciente. limitador.Pausado se propaga tal cual."""
    if config.DEMO:
        raise ErrorWallapop("modo demo: no se hacen peticiones a Wallapop")
    url = ruta if ruta.startswith("http") else API + ruta
    ultimo = None
    for n in range(intentos):
        limitador.esperar_turno("wallapop")
        CONTADOR["wallapop"] += 1
        try:
            r = cliente().get(url, params=params)
        except httpx.HTTPError as e:
            ultimo = f"{type(e).__name__}: {e}"
        else:
            if r.status_code == 404:
                raise NoExiste(url)
            if r.status_code in (403, 429) or (r.status_code == 200 and _parece_captcha(r)):
                motivo = f"HTTP {r.status_code}{' (captcha)' if r.status_code == 200 else ''} en {ruta}"
                limitador.frenar("wallapop", MINUTOS_FRENO, motivo)
                raise Frenado(motivo)
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError:
                    ultimo = "respuesta no JSON"
            elif 400 <= r.status_code < 500:
                raise ErrorWallapop(f"HTTP {r.status_code} en {ruta}: {r.text[:200]}")
            else:
                ultimo = f"HTTP {r.status_code}"
        if n < intentos - 1:
            time.sleep(espera * (4 ** n))
    raise ErrorWallapop(f"{ruta}: {ultimo} tras {intentos} intentos")


def bajar_imagen(url: str, intentos: int = 2) -> bytes | None:
    """Baja una imagen del CDN (limitador propio 'wallapop_cdn'). None si no se puede."""
    if config.DEMO:
        return None
    for n in range(intentos):
        limitador.esperar_turno("wallapop_cdn")
        CONTADOR["wallapop_cdn"] += 1
        try:
            r = cliente().get(url, headers={"Accept": "image/*"})
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                return r.content
            if r.status_code in (403, 404, 410):
                return None
        except httpx.HTTPError:
            pass
        time.sleep(3 * (n + 1))
    return None
