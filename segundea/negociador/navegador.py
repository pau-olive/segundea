"""Navegador propio del negociador (Playwright + Chromium headless) con perfil persistente.

Perfil, cookies y capturas en <SEGUNDEA_DATOS>/navegador-wallapop/ (fuera del repositorio).
Navegador dedicado, nunca el del usuario. Español, zona Europe/Madrid.

    with abrir() as nav:
        nav.page.goto(...)
        nav.escribir(localizador, "Hola!")
        nav.captura("paso")
"""
import contextlib
import os
import random
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .. import config


def _dir() -> Path:
    return Path(os.environ.get("SEGUNDEA_NAVEGADOR_DIR", os.path.join(config.DATOS_DIR, "navegador-wallapop")))

USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/138.0.0.0 Safari/537.36")


def factor() -> float:
    """Escala de todas las esperas (1 = humano; las pruebas usan 0.01)."""
    return float(os.environ.get("SEGUNDEA_RITMO_FACTOR", "1"))


def perfil_dir() -> Path:
    return _dir() / "perfil"


def capturas_dir() -> Path:
    return _dir() / "capturas"


def sesion_path() -> Path:
    return _dir() / "sesion.json"


def guardar_sesion(nav) -> None:
    """Copia de las cookies a sesion.json (solo lectura para Pau): Chromium guarda las del perfil a su ritmo
    y, si se cierra con prisa (servidor cargado), una sesión recién iniciada podía no llegar al disco."""
    ruta = sesion_path()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    nav.contexto.storage_state(path=str(ruta))
    os.chmod(ruta, 0o600)


@dataclass
class Navegador:
    page: object
    contexto: object
    rng: random.Random = field(default_factory=random.Random)
    diagnostico: bool = False
    pasos: list = field(default_factory=list)

    # ── ritmo humano ──
    def pausa(self, minimo: float = 0.6, maximo: float = 2.2) -> None:
        self.page.wait_for_timeout(int(self.rng.uniform(minimo, maximo) * 1000 * factor()))

    def escribir(self, loc, texto: str) -> None:
        """Teclea con retrasos variables entre teclas, pausas en signos y algún parón de «pensar»."""
        loc.click()
        self.pausa(0.3, 0.9)
        for ch in texto:
            loc.press_sequentially(ch, delay=0)
            espera = self.rng.uniform(0.05, 0.19)
            if ch in ",.?!¿¡":
                espera += self.rng.uniform(0.2, 0.6)
            elif ch == " " and self.rng.random() < 0.06:
                espera += self.rng.uniform(0.5, 1.4)
            self.page.wait_for_timeout(int(espera * 1000 * factor()))

    def clic(self, loc) -> None:
        loc.scroll_into_view_if_needed()
        self.pausa(0.4, 1.3)
        loc.click()

    # ── diagnóstico ──
    def captura(self, nombre: str, siempre: bool = False) -> str | None:
        """Guarda una captura del paso si está el modo diagnóstico (o `siempre`, p.ej. ante un error)."""
        if not (self.diagnostico or siempre):
            return None
        capturas_dir().mkdir(parents=True, exist_ok=True)
        limpio = re.sub(r"[^\w-]+", "_", nombre)[:60]
        ruta = capturas_dir() / f"{datetime.now():%Y%m%d-%H%M%S}-{len(self.pasos):02d}-{limpio}.png"
        try:
            self.page.screenshot(path=str(ruta), full_page=False)
        except Exception as e:  # una captura nunca tumba el proceso
            return f"(sin captura: {e})"
        self.pasos.append(str(ruta))
        return str(ruta)


@contextlib.contextmanager
def abrir(headless: bool = True, diagnostico: bool = False, perfil: Path | None = None):
    """Abre Chromium con el perfil persistente (cookies incluidas). Siempre se cierra al salir."""
    from playwright.sync_api import sync_playwright
    perfil = perfil or perfil_dir()
    perfil.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(perfil), headless=headless, locale="es-ES", timezone_id="Europe/Madrid",
            viewport={"width": 1366, "height": 850}, user_agent=USER_AGENT,
            extra_http_headers={"Accept-Language": "es-ES,es;q=0.9"},
            args=["--disable-blink-features=AutomationControlled"])
        try:
            if sesion_path().exists():
                import json
                try:
                    ctx.add_cookies(json.loads(sesion_path().read_text()).get("cookies", []))
                except Exception:  # copia rota: se sigue con lo que tenga el perfil
                    pass
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(45000)              # servidor de casa a veces muy cargado
            page.set_default_navigation_timeout(60000)
            yield Navegador(page=page, contexto=ctx, rng=random.Random(time.time_ns()), diagnostico=diagnostico)
        finally:
            ctx.close()
