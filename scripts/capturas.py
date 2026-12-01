"""Capturas reales de la web contra la API en marcha con la base de demo.

    python scripts/capturas.py [--base http://127.0.0.1:8740] [--salida docs/screenshots]

Entra con el usuario de la demo (demo/demo), recorre las pantallas principales y guarda PNG.
Requiere `pip install playwright && python -m playwright install chromium`.
"""
import argparse
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:8740")
    p.add_argument("--salida", default="docs/screenshots")
    p.add_argument("--usuario", default="demo")
    p.add_argument("--clave", default="demo")
    a = p.parse_args()
    out = Path(a.salida)
    out.mkdir(parents=True, exist_ok=True)
    base = a.base.rstrip("/")
    errores: list[str] = []
    with sync_playwright() as pw:
        nav = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        ctx = nav.new_context(viewport={"width": 1366, "height": 860}, locale="es-ES",
                              timezone_id="Europe/Madrid", color_scheme="light")
        pag = ctx.new_page()
        pag.on("pageerror", lambda e: errores.append(str(e)))

        pag.goto(f"{base}/#/entrar")
        pag.wait_for_timeout(1500)
        pag.screenshot(path=out / "01-entrar.png")
        pag.get_by_label("Usuario").fill(a.usuario)
        pag.get_by_label("Contraseña").fill(a.clave)
        pag.get_by_role("button", name="Entrar").click()
        pag.wait_for_url(f"{base}/#/")

        def foto(ruta: str, nombre: str, espera: int = 2500, alto: int | None = None) -> None:
            pag.goto(f"{base}/#{ruta}")
            pag.wait_for_timeout(espera)
            pag.screenshot(path=out / f"{nombre}.png", full_page=alto is None)

        foto("/", "02-inicio")
        foto("/oportunidades", "03-oportunidades")
        primera = pag.locator("a[href^='#/oportunidades/']").first
        primera.click()
        pag.wait_for_timeout(3000)
        pag.screenshot(path=out / "04-detalle-oportunidad.png", full_page=True)
        foto("/mercado", "05-mercado")
        pag.locator("a[href^='#/mercado/']").first.click()
        pag.wait_for_timeout(3000)
        pag.screenshot(path=out / "06-ficha-mercado.png", full_page=True)
        foto("/negociaciones", "07-negociaciones")
        pag.locator("a[href^='#/negociaciones/']").first.click()
        pag.wait_for_timeout(2500)
        pag.screenshot(path=out / "08-negociacion-borrador.png", full_page=True)
        foto("/cuentas", "09-cuentas")
        nav.close()
    if errores:
        raise SystemExit("Errores de JavaScript: " + "; ".join(errores))
    print("capturas en", out)


if __name__ == "__main__":
    main()
