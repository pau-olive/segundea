"""Ritmo humano: contestar a los minutos, nunca de madrugada (23-8 h, hora de España)."""
import random
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

ESPANA = ZoneInfo("Europe/Madrid")
HORA_INICIO, HORA_FIN = 8, 23


def ahora() -> datetime:
    return datetime.now(ESPANA)


def es_horario(momento: datetime) -> bool:
    h = momento.astimezone(ESPANA).hour
    return HORA_INICIO <= h < HORA_FIN


def siguiente_hueco(momento: datetime, rng: random.Random | None = None) -> datetime:
    """Si cae de madrugada, lo pasa a las 8 h y pico del día siguiente (o del mismo día si es antes de las 8)."""
    rng = rng or random.Random()
    m = momento.astimezone(ESPANA)
    if es_horario(m):
        return m
    dia = m.date() if m.hour < HORA_INICIO else m.date() + timedelta(days=1)
    base = datetime.combine(dia, time(HORA_INICIO), ESPANA)
    return base + timedelta(minutes=rng.randint(5, 75))


def programar(desde: datetime | None = None, rng: random.Random | None = None,
              min_minutos: int = 3, max_minutos: int = 25) -> datetime:
    """Cuándo enviaría una persona la respuesta: unos minutos después, en horario de día."""
    rng = rng or random.Random()
    base = (desde or ahora()).astimezone(ESPANA)
    return siguiente_hueco(base + timedelta(minutes=rng.randint(min_minutos, max_minutos), seconds=rng.randint(0, 59)), rng)


def dia(momento: datetime) -> "datetime.date":
    return momento.astimezone(ESPANA).date()
