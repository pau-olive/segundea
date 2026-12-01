"""Sirve la web (web/dist) en «/» con fallback de SPA a index.html.
Caché: /assets/* lleva hash en el nombre (Vite) → un año e immutable; index.html y el resto → no-cache.
La carpeta se busca en cada petición: si se compila la web después, no hace falta reiniciar la API."""
import os
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, HTMLResponse

from .comun import ErrorApi

router = APIRouter()

RAIZ = Path(__file__).resolve().parents[2]
CACHE_ASSETS = "public, max-age=31536000, immutable"
CACHE_NO = "no-cache"

PAGINA_SIN_WEB = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Segundea</title>
<style>body{font-family:system-ui,sans-serif;max-width:36rem;margin:3rem auto;padding:0 1rem;color:#222;background:#fafafa}
code{background:#eee;padding:.1rem .3rem;border-radius:4px}</style></head><body>
<h1>Segundea</h1><p>La API funciona, pero la web aún no está compilada (no existe <code>web/dist</code>).</p>
<p>Compílala con <code>cd web &amp;&amp; npm run build</code>. Estado: <a href="/api/salud">/api/salud</a>.</p>
</body></html>"""


def dir_web() -> Path:
    return Path(os.environ.get("SEGUNDEA_WEB_DIST") or RAIZ / "web" / "dist").resolve()


@router.api_route("/{ruta:path}", methods=["GET", "HEAD"], include_in_schema=False)
def web(ruta: str):
    if ruta == "api" or ruta.startswith("api/"):
        raise ErrorApi(404, "Esa ruta de la API no existe")
    base = dir_web()
    indice = base / "index.html"
    if not indice.is_file():
        return HTMLResponse(PAGINA_SIN_WEB, headers={"Cache-Control": CACHE_NO})
    if ruta:
        f = (base / ruta).resolve()
        if f.is_file() and f.is_relative_to(base):    # nada fuera de web/dist
            cache = CACHE_ASSETS if f.relative_to(base).parts[0] == "assets" else CACHE_NO
            return FileResponse(f, headers={"Cache-Control": cache})
        if ruta.startswith("assets/"):                 # un asset que no existe no es una página
            raise ErrorApi(404, "Ese archivo no existe")
    return FileResponse(indice, headers={"Cache-Control": CACHE_NO})
