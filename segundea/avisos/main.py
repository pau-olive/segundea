"""python -m segundea avisos [--una-vez] [--resumen] [--prueba]

Bucle que nunca muere: crea avisos de chollos, envíos y contabilidad, vigila la salud, encola el resumen de las 21:00,
envía la cola por Telegram/ntfy/Expo, recoge los botones de Telegram, hace ping al latido externo
(HEALTHCHECK_URL) y `latido('avisos')` en cada vuelta buena.

  --una-vez   una sola vuelta (para cron o pruebas)
  --resumen   encola el resumen diario ahora mismo y lo envía
  --prueba    encola un aviso de prueba y lo envía (para comprobar los canales)
"""
import logging
import time

from ..salud import latido, fallo, aviso_sistema
from .canales import canales_activos
from .chollos import crear_avisos_chollos
from .envios import crear_avisos_envios
from .fiscal import crear_avisos_fiscales
from .envio import enviar_pendientes
from .resumen import resumen_si_toca
from .telegram_botones import recoger_pulsaciones
from .vigilante import vigilar, ping_externo
from .comun import env

log = logging.getLogger("segundea.avisos")
CADA_SEG = 30           # una vuelta completa cada ~30 s
CADA_PING_SEG = 60


def vuelta(estado: dict) -> bool:
    """Una vuelta. Cada paso va aparte: si uno falla, los demás siguen. True si todo fue bien."""
    bien = True
    abiertos: list[str] = []
    pasos = [("chollos", crear_avisos_chollos), ("envios", crear_avisos_envios), ("fiscal", crear_avisos_fiscales),
             ("vigilante", vigilar),
             ("resumen", resumen_si_toca),
             ("envio", enviar_pendientes)]
    for nombre, fn in pasos:
        try:
            r = fn()
            if nombre == "vigilante":
                abiertos = r["abiertos"]
            estado[nombre] = r
        except Exception as e:                         # noqa: BLE001
            bien = False
            log.exception("avisos: paso %s", nombre)
            try:
                fallo("avisos", e)
            except Exception:                          # noqa: BLE001 — ni la BD responde
                pass
    if time.monotonic() - estado.get("_ping", 0) >= CADA_PING_SEG:
        if ping_externo(abiertos):
            estado["_ping"] = time.monotonic()
    if bien:
        try:
            latido("avisos", canales=canales_activos(), incidentes=len(abiertos))
        except Exception:                              # noqa: BLE001
            log.exception("latido avisos")
    return bien


def esperar(segundos: float) -> None:
    """Espera entre vueltas; si hay Telegram, la espera es el long polling de los botones."""
    fin = time.monotonic() + segundos
    while (resto := fin - time.monotonic()) > 1:
        if env("TELEGRAM_TOKEN") and env("TELEGRAM_CHAT_ID"):
            try:
                if recoger_pulsaciones(espera_seg=int(min(resto, 25))):
                    enviar_pendientes()                # p.ej. avisos nuevos que dispara una acción
                continue
            except Exception as e:                     # noqa: BLE001
                log.warning("getUpdates de Telegram: %s", e)
        time.sleep(min(resto, 5))


def main(args=None) -> None:
    args = args or []
    logging.basicConfig(level=logging.INFO, format="%(asctime)s avisos %(levelname)s %(message)s")
    if "--prueba" in args:
        aviso_sistema("Prueba de Segundea", "Si lees esto, los avisos llegan.", tipo="sistema")
        print("canales:", canales_activos(), "· entregados:", enviar_pendientes())
        return
    if "--resumen" in args:
        resumen_si_toca(forzar=True)
        print("canales:", canales_activos(), "· entregados:", enviar_pendientes())
        return
    estado: dict = {}
    if "--una-vez" in args:
        print("vuelta buena" if vuelta(estado) else "vuelta con errores",
              {k: v for k, v in estado.items() if not k.startswith("_")})
        return
    log.info("avisos en marcha · canales: %s", canales_activos() or "ninguno (solo se encolan)")
    while True:                                        # nunca muere
        inicio = time.monotonic()
        try:
            vuelta(estado)
        except Exception:                              # noqa: BLE001
            log.exception("vuelta de avisos")
        try:
            esperar(max(5.0, CADA_SEG - (time.monotonic() - inicio)))
        except Exception:                              # noqa: BLE001
            time.sleep(10)
