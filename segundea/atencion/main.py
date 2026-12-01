"""Bucle de atención:  python -m segundea atencion [--una-vez] [--cada SEG]   (falta darlo de alta en __main__)

La lectura de chats la hace el ciclo del canal del negociador (`canal_wallapop.leer_respuestas()` ya pasa los
de NUESTROS anuncios a `atencion.procesar`). Este bucle solo ENVÍA lo pendiente de atención según el modo
(`enviar_pendientes`). Nunca muere por un error puntual.
"""
import argparse
import logging
import time

from ..salud import fallo, latido
from . import nucleo

log = logging.getLogger("segundea.atencion")


def una_vuelta() -> dict:
    return nucleo.enviar_pendientes()


def main(args=None) -> None:
    p = argparse.ArgumentParser(prog="python -m segundea atencion")
    p.add_argument("--una-vez", action="store_true", help="una sola vuelta y salir")
    p.add_argument("--cada", type=int, default=120, help="segundos entre vueltas")
    o = p.parse_args(args or [])
    logging.basicConfig(level=logging.INFO, format="%(asctime)s atencion %(levelname)s %(message)s")
    while True:
        try:
            r = una_vuelta()
            latido("atencion", **r)
        except Exception as e:  # nunca muere
            log.exception("error en la vuelta")
            try:
                fallo("atencion", e)
            except Exception:
                log.exception("ni siquiera se pudo registrar el fallo")
        if o.una_vez:
            return
        time.sleep(o.cada)
