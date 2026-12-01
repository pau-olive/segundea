"""Bucle del negociador:  python -m segundea negociador [--una-vez] [--cada SEG]

Cada vuelta: crea negociaciones para oportunidades en 'negociando' sin negociación, cierra las de
anuncios vendidos/desaparecidos, programa recordatorios a quien no contesta y reabre las perdidas
cuyo anuncio ha bajado de precio. En modo 'aprobado'/'auto', cada 5-10 min abre el navegador propio
y envía lo pendiente y lee respuestas (canal_wallapop). Nunca muere por un error puntual.
"""
import argparse
import logging
import random
import time

from ..db import ajuste
from ..salud import fallo, latido
from . import nucleo

log = logging.getLogger("segundea.negociador")


def una_vuelta() -> dict:
    r = {"creadas": nucleo.crear_pendientes(),
         "anuncios_terminados": nucleo.revisar_anuncios(),
         "sin_respuesta": nucleo.revisar_sin_respuesta(),
         "reabiertas": nucleo.revisar_bajadas()}
    return r


_proximo_canal = 0.0


def vuelta_canal(ahora: float | None = None) -> dict | None:
    """Envía/lee por Wallapop cada 5-10 min si el modo es 'aprobado' o 'auto'. En 'borrador', nada."""
    global _proximo_canal
    modo = ajuste("negociador_modo", "borrador")
    if modo not in ("aprobado", "auto"):
        return None
    ahora = time.monotonic() if ahora is None else ahora
    if ahora < _proximo_canal:
        return None
    _proximo_canal = ahora + random.uniform(300, 600)
    from . import canal_wallapop
    return canal_wallapop.ciclo(modo)


def main(args=None) -> None:
    p = argparse.ArgumentParser(prog="python -m segundea negociador")
    p.add_argument("--una-vez", action="store_true", help="una sola vuelta y salir")
    p.add_argument("--cada", type=int, default=60, help="segundos entre vueltas")
    o = p.parse_args(args or [])
    logging.basicConfig(level=logging.INFO, format="%(asctime)s negociador %(levelname)s %(message)s")
    while True:
        try:
            r = una_vuelta()
            canal = vuelta_canal()
            if canal:
                r.update({f"canal_{k}": v for k, v in canal.items()})
            latido("negociador", **r)
            if any(r.values()):
                log.info("vuelta: %s", r)
        except Exception as e:  # nunca muere
            log.exception("error en la vuelta")
            try:
                fallo("negociador", e)
            except Exception:
                log.exception("ni siquiera se pudo registrar el fallo")
        if o.una_vez:
            return
        time.sleep(o.cada)
