"""Pulsaciones de los botones de Telegram (long polling con getUpdates).

Solo se aceptan pulsaciones que vienen del chat TELEGRAM_CHAT_ID. Cada pulsación se aplica con
`segundea.acciones.aplicar_accion(anuncio_id, accion, origen='telegram')`, se contesta el callback y
se edita el mensaje con el resultado (quitando los botones si ha ido bien).
"""
import html
import logging

from ..db import conn
from .canales import telegram, texto_telegram, ErrorCanal, BOTONES
from .comun import env, leer_estado, poner_estado

log = logging.getLogger("segundea.avisos")
ACCIONES = {a for a, _ in BOTONES}
HECHO = {"comprar": "Comprado", "negociar": "Negociando", "descartar": "Descartado"}
ESTADOS_CERRADOS = {"aprobada", "comprada", "descartada", "caducada", "negociando"}


def _resultado_texto(accion: str, r: dict) -> str:
    texto = HECHO[accion]
    if r.get("stock_id"):
        texto += f" · stock #{r['stock_id']} (en camino)"
    if r.get("negociacion_id"):
        texto += f" · negociación #{r['negociacion_id']} en borrador"
    return texto


def _editar(cb: dict, aviso: dict | None, linea: str, quitar_botones: bool) -> None:
    msg = cb.get("message") or {}
    if not msg:
        return
    limite = 1024 if "photo" in msg else 4096
    pie = f"\n\n<b>{html.escape(linea)}</b>"
    if aviso:
        nuevo = texto_telegram(aviso, limite - len(pie)) + pie
    else:
        nuevo = html.escape((msg.get("caption") if "photo" in msg else msg.get("text")) or "")[:limite - len(pie)] + pie
    params = {"chat_id": msg["chat"]["id"], "message_id": msg["message_id"], "parse_mode": "HTML"}
    if quitar_botones:
        params["reply_markup"] = {"inline_keyboard": []}
    try:
        if "photo" in msg:
            telegram("editMessageCaption", caption=nuevo, **params)
        else:
            telegram("editMessageText", text=nuevo, **params)
    except ErrorCanal as e:
        log.warning("no se pudo editar el mensaje de Telegram: %s", e)


def procesar_callback(cb: dict) -> str:
    """Aplica una pulsación. Devuelve el texto contestado (útil en las pruebas)."""
    chat = str(((cb.get("message") or {}).get("chat") or {}).get("id", ""))
    if not env("TELEGRAM_CHAT_ID") or chat != str(env("TELEGRAM_CHAT_ID")):
        log.warning("pulsación de Telegram de un chat no autorizado: %s", chat)
        telegram("answerCallbackQuery", callback_query_id=cb["id"], text="No autorizado")
        return "No autorizado"
    partes = (cb.get("data") or "").split(":")
    if len(partes) != 3 or partes[0] != "s" or partes[1] not in ACCIONES or not partes[2].isdigit():
        telegram("answerCallbackQuery", callback_query_id=cb["id"], text="Botón desconocido")
        return "Botón desconocido"
    accion, aviso_id = partes[1], int(partes[2])
    with conn() as c:
        av = c.execute("select * from avisos where id=%s", (aviso_id,)).fetchone()
        anuncio_id = (av or {}).get("datos", {}).get("anuncio_id") if av else None
        op = c.execute("select estado from oportunidades where anuncio_id=%s", (anuncio_id,)).fetchone() \
            if anuncio_id else None
    if not op:
        texto, ok = "Esa oportunidad ya no existe", False
    elif op["estado"] in ESTADOS_CERRADOS:
        # doble toque o ya decidido desde la web: no se repite la acción
        texto, ok = f"Ya estaba: {op['estado']}", False
    else:
        try:
            from ..acciones import aplicar_accion          # lo escribe el agente de oportunidades
            r = aplicar_accion(anuncio_id, accion, origen="telegram")
            ok = bool(r.get("ok"))
            texto = _resultado_texto(accion, r) if ok else f"No se pudo: {r.get('error') or r.get('estado')}"
        except Exception as e:                              # noqa: BLE001
            log.exception("aplicar_accion desde Telegram")
            texto, ok = f"Error: {str(e)[:150]}", False
    telegram("answerCallbackQuery", callback_query_id=cb["id"], text=texto[:200], show_alert=not ok)
    _editar(cb, av, texto, quitar_botones=ok or texto.startswith("Ya estaba"))
    return texto


def recoger_pulsaciones(espera_seg: int = 20) -> int:
    """Una ronda de getUpdates (bloquea hasta `espera_seg` si no hay nada). Devuelve nº procesadas."""
    offset = leer_estado("telegram_offset", 0)
    updates = telegram("getUpdates", offset=offset, timeout=espera_seg, allowed_updates=["callback_query"])
    hechas = 0
    for u in updates:
        # se guarda el offset ANTES de procesar: una pulsación nunca se aplica dos veces
        poner_estado("telegram_offset", u["update_id"] + 1)
        if "callback_query" in u:
            try:
                procesar_callback(u["callback_query"])
                hechas += 1
            except Exception:                               # noqa: BLE001
                log.exception("pulsación de Telegram")
    return hechas
