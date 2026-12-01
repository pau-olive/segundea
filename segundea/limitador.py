"""Limitador compartido (token bucket en la tabla `limitador`), para que TODOS los procesos
juntos no pasen del ritmo permitido por plataforma. Uso obligatorio antes de cada petición:

    from segundea.limitador import esperar_turno, frenar
    esperar_turno("wallapop")          # bloquea hasta que hay turno
    ...si la plataforma responde 403/429/captcha:
    frenar("wallapop", minutos=30, motivo="429")
"""
import random
import time
from .db import conn
from .salud import aviso_sistema


class Pausado(Exception):
    pass


def _intento(clave: str) -> float:
    """Devuelve 0 si consigue turno, o los segundos a esperar. Lanza Pausado si hay freno."""
    with conn() as c:
        r = c.execute("""select tokens, capacidad, por_segundo, extract(epoch from now()-actualizado) as dt,
                                pausado_hasta > now() as pausado,
                                extract(epoch from pausado_hasta-now()) as falta
                         from limitador where clave=%s for update""", (clave,)).fetchone()
        if r is None:
            raise KeyError(f"limitador sin clave {clave}")
        if r["pausado"]:
            raise Pausado(f"{clave} pausado {int(r['falta'])} s más")
        tokens = min(r["capacidad"], r["tokens"] + float(r["dt"]) * r["por_segundo"])
        if tokens >= 1:
            c.execute("update limitador set tokens=%s, actualizado=now() where clave=%s", (tokens - 1, clave))
            return 0.0
        c.execute("update limitador set tokens=%s, actualizado=now() where clave=%s", (tokens, clave))
        return (1 - tokens) / r["por_segundo"]


def esperar_turno(clave: str, max_espera: float = 300) -> None:
    inicio = time.monotonic()
    while True:
        falta = _intento(clave)
        if falta == 0:
            time.sleep(random.uniform(0.2, 1.2))   # ritmo humano
            return
        if time.monotonic() - inicio > max_espera:
            raise TimeoutError(f"sin turno en {clave} tras {max_espera}s")
        time.sleep(min(falta, 5) + random.uniform(0, 0.5))


# Claves que salen por la misma IP de casa: si Wallapop bloquea al radar (API o imágenes), también se para
# el chat de la cuenta de Pau, para no seguir llamando desde una IP marcada. Un freno del chat solo para el chat.
MISMA_IP = {"wallapop": ("wallapop", "wallapop_cdn", "wallapop_chat"),
            "wallapop_cdn": ("wallapop", "wallapop_cdn", "wallapop_chat")}


def frenar(clave: str, minutos: int, motivo: str) -> None:
    claves = list(MISMA_IP.get(clave, (clave,)))
    with conn() as c:
        c.execute("""update limitador set pausado_hasta = greatest(coalesce(pausado_hasta, now()),
                                                                now() + make_interval(mins => %s))
                     where clave = any(%s)""", (minutos, claves))
    aviso_sistema(f"Freno en {clave}", f"Pausado {minutos} min: {motivo}")
