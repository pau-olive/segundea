"""Piezas comunes de los avisos: configuración leída en cada llamada (para poder cambiarla sin
reiniciar y en las pruebas), estado interno en `avisos_estado` y hora de España."""
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from ..db import conn

MADRID = ZoneInfo("Europe/Madrid")


def env(nombre: str, defecto: str = "") -> str:
    """Variable de entorno (las de config.py se leen al importar; aquí se leen al momento)."""
    from .. import config
    return os.environ.get(nombre) or getattr(config, nombre, "") or defecto


def telegram_api() -> str:
    return env("TELEGRAM_API_URL", "https://api.telegram.org").rstrip("/")


def expo_url() -> str:
    return env("EXPO_PUSH_URL", "https://exp.host/--/api/v2/push/send")


def api_publica() -> str:
    """URL pública de la API de Segundea (para los botones de ntfy), p.ej. https://segundea.midominio.es"""
    return env("SEGUNDEA_API_URL").rstrip("/")


def ahora_madrid() -> datetime:
    return datetime.now(MADRID)


def leer_estado(clave: str, defecto=None):
    with conn() as c:
        r = c.execute("select valor from avisos_estado where clave=%s", (clave,)).fetchone()
    return r["valor"] if r else defecto


def poner_estado(clave: str, valor) -> None:
    with conn() as c:
        c.execute("""insert into avisos_estado(clave, valor) values (%s, %s::jsonb)
                     on conflict (clave) do update set valor=excluded.valor, actualizado=now()""",
                  (clave, json.dumps(valor, default=str)))


def euros(x) -> str:
    """255 → '255 €' · 48.5 → '48,5 €' (formato español, sin decimales si no hacen falta)."""
    if x is None:
        return "—"
    x = float(x)
    if abs(x - round(x)) < 0.05:
        return f"{int(round(x)):,} €".replace(",", ".")
    return f"{x:,.1f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def con_signo(x) -> str:
    return ("+" if float(x) >= 0 else "−") + euros(abs(float(x)))
