"""Envío de la cola `avisos` por todos los canales configurados.

Sin duplicados: cada aviso guarda en `canales` qué canal ya lo entregó; un reintento solo va a los
que fallaron. `enviado_en` se pone cuando todos los canales activos lo han entregado.
Reintentos con espera creciente (1, 2, 4… hasta 60 min), máximo MAX_INTENTOS; solo avisos de las
últimas MAX_HORAS (si un canal se configura tarde, no llega una avalancha de avisos viejos).
"""
import json
import logging

from ..db import conn
from .canales import ENVIADORES, canales_activos

log = logging.getLogger("segundea.avisos")
MAX_INTENTOS = 8
MAX_HORAS = 24


def _reclamar(limite: int) -> list[dict]:
    """Marca un intento en los avisos que tocan ahora (skip locked: dos procesos no cogen el mismo)."""
    with conn() as c:
        return c.execute("""
            update avisos set intentos = intentos + 1, ultimo_intento = now()
             where id in (
                select id from avisos
                 where enviado_en is null and intentos < %s
                   and creado_en > now() - make_interval(hours => %s)
                   and (ultimo_intento is null
                        or ultimo_intento < now() - make_interval(mins => least(power(2, intentos - 1), 60)::int))
                 order by id
                 limit %s
                 for update skip locked)
            returning *""", (MAX_INTENTOS, MAX_HORAS, limite)).fetchall()


def enviar_aviso(aviso: dict, activos: list[str]) -> bool:
    """Intenta los canales pendientes de un aviso. True si queda entregado en todos."""
    hechos = dict(aviso.get("canales") or {})
    errores = []
    for canal in activos:
        if (hechos.get(canal) or {}).get("ok"):
            continue
        try:
            info = ENVIADORES[canal](aviso)
            hechos[canal] = {"ok": True, **info}
        except Exception as e:                       # noqa: BLE001 — un canal caído no para a los demás
            hechos[canal] = {"ok": False, "error": str(e)[:300]}
            errores.append(f"{canal}: {e}")
            log.warning("aviso %s por %s falló: %s", aviso["id"], canal, e)
    completo = not errores
    with conn() as c:
        c.execute("""update avisos set canales = %s::jsonb, error_envio = %s,
                            enviado_en = case when %s then now() else enviado_en end
                      where id = %s""",
                  (json.dumps(hechos, default=str), "; ".join(errores)[:1000] or None, completo, aviso["id"]))
    return completo


def enviar_pendientes(limite: int = 50) -> int:
    """Envía los avisos pendientes por Telegram/ntfy/Expo. Devuelve cuántos han quedado entregados."""
    activos = canales_activos()
    if not activos:
        return 0
    return sum(1 for a in _reclamar(limite) if enviar_aviso(a, activos))
