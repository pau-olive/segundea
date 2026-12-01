"""Canales de envío. Cada uno es opcional: solo se usa si está configurado.

  telegram  TELEGRAM_TOKEN + TELEGRAM_CHAT_ID   (TELEGRAM_API_URL para pruebas)
  ntfy      NTFY_URL = https://servidor/tema    (NTFY_TOKEN opcional; SEGUNDEA_API_URL para los botones)
  expo      tokens de la tabla push_tokens       (EXPO_PUSH_URL para pruebas, EXPO_ACCESS_TOKEN opcional)

Cada función `enviar_<canal>(aviso)` devuelve un dict con lo que guardar del envío o lanza excepción.
"""
import html
import json
from urllib.parse import urlsplit

import httpx

from ..db import conn
from .comun import env, telegram_api, expo_url, api_publica

TIMEOUT = httpx.Timeout(20.0, connect=10.0)
BOTONES = [("comprar", "Comprar"), ("negociar", "Negociar"), ("descartar", "Descartar")]


class ErrorCanal(Exception):
    pass


def canales_activos() -> list[str]:
    activos = []
    if env("TELEGRAM_TOKEN") and env("TELEGRAM_CHAT_ID"):
        activos.append("telegram")
    if env("NTFY_URL"):
        activos.append("ntfy")
    with conn() as c:
        if c.execute("select 1 from push_tokens limit 1").fetchone():
            activos.append("expo")
    return activos


def _con_botones(aviso: dict) -> bool:
    d = aviso.get("datos") or {}
    return bool(d.get("botones") and d.get("anuncio_id"))


# ───────────── Telegram ─────────────
def telegram(metodo: str, **params) -> dict:
    """Llama a la API de bots. Devuelve `result` o lanza ErrorCanal con la descripción."""
    url = f"{telegram_api()}/bot{env('TELEGRAM_TOKEN')}/{metodo}"
    timeout = TIMEOUT if "timeout" not in params else httpx.Timeout(params["timeout"] + 15, connect=10.0)
    r = httpx.post(url, json=params, timeout=timeout)
    try:
        j = r.json()
    except ValueError:
        raise ErrorCanal(f"telegram {metodo}: HTTP {r.status_code}")
    if not j.get("ok"):
        raise ErrorCanal(f"telegram {metodo}: {j.get('description') or r.status_code}")
    return j["result"]


def teclado(aviso_id: int) -> dict:
    # callback_data ≤ 64 bytes: "s:<accion>:<aviso_id>" (el anuncio se busca en avisos.datos)
    return {"inline_keyboard": [[{"text": t, "callback_data": f"s:{a}:{aviso_id}"} for a, t in BOTONES]]}


def texto_telegram(aviso: dict, limite: int) -> str:
    d = aviso.get("datos") or {}
    texto = f"<b>{html.escape(aviso['titulo'])}</b>"
    if aviso.get("cuerpo"):
        texto += "\n" + html.escape(aviso["cuerpo"])
    enlace = f'\n<a href="{html.escape(d["url"], quote=True)}">Ver anuncio</a>' if d.get("url") else ""
    if len(texto) + len(enlace) > limite:
        texto = texto[: limite - len(enlace) - 1] + "…"
    return texto + enlace


def enviar_telegram(aviso: dict) -> dict:
    d = aviso.get("datos") or {}
    chat = env("TELEGRAM_CHAT_ID")
    extra = {"reply_markup": teclado(aviso["id"])} if _con_botones(aviso) else {}
    if d.get("foto"):
        try:
            r = telegram("sendPhoto", chat_id=chat, photo=d["foto"], caption=texto_telegram(aviso, 1024),
                         parse_mode="HTML", **extra)
            return {"mensaje_id": r["message_id"], "foto": True}
        except ErrorCanal as e:
            # foto caducada o que Telegram no puede bajar → mandamos solo el texto
            if "photo" not in str(e).lower() and "file" not in str(e).lower() and "url" not in str(e).lower():
                raise
    r = telegram("sendMessage", chat_id=chat, text=texto_telegram(aviso, 4096), parse_mode="HTML",
                 disable_web_page_preview=False, **extra)
    return {"mensaje_id": r["message_id"], "foto": False}


# ───────────── ntfy ─────────────
def _ntfy_destino() -> tuple[str, str]:
    p = urlsplit(env("NTFY_URL"))
    partes = p.path.rstrip("/").rsplit("/", 1)
    if len(partes) != 2 or not partes[1]:
        raise ErrorCanal("NTFY_URL debe ser https://servidor/tema")
    return f"{p.scheme}://{p.netloc}{partes[0]}/", partes[1]


def enviar_ntfy(aviso: dict) -> dict:
    base, tema = _ntfy_destino()
    d = aviso.get("datos") or {}
    prioridad = {"chollo": 4, "envio": 4, "vigilante": 4 if not d.get("recuperado") else 3}.get(aviso["tipo"], 3)
    cuerpo = {"topic": tema, "title": aviso["titulo"], "message": aviso.get("cuerpo") or aviso["titulo"],
              "priority": prioridad, "tags": [aviso["tipo"]]}
    if d.get("url"):
        cuerpo["click"] = d["url"]
    if d.get("foto"):
        cuerpo["attach"] = d["foto"]
    api = api_publica()
    if _con_botones(aviso) and api and env("SEGUNDEA_TOKEN"):
        url = f"{api}/api/oportunidades/{d['anuncio_id']}/accion"
        cuerpo["actions"] = [
            {"action": "http", "label": t, "url": url, "method": "POST", "clear": True,
             "headers": {"Authorization": f"Bearer {env('SEGUNDEA_TOKEN')}", "Content-Type": "application/json"},
             "body": json.dumps({"accion": a})}
            for a, t in BOTONES]
    cabeceras = {"Authorization": f"Bearer {env('NTFY_TOKEN')}"} if env("NTFY_TOKEN") else {}
    r = httpx.post(base, json=cuerpo, headers=cabeceras, timeout=TIMEOUT)
    if r.status_code >= 300:
        raise ErrorCanal(f"ntfy: HTTP {r.status_code} {r.text[:200]}")
    try:
        return {"id": r.json().get("id")}
    except ValueError:
        return {}


# ───────────── Expo push ─────────────
def enviar_expo(aviso: dict) -> dict:
    with conn() as c:
        tokens = [r["token"] for r in c.execute("select token from push_tokens").fetchall()]
    if not tokens:
        return {"tokens": 0}
    d = aviso.get("datos") or {}
    cabeceras = {"Accept": "application/json", "Content-Type": "application/json"}
    if env("EXPO_ACCESS_TOKEN"):
        cabeceras["Authorization"] = f"Bearer {env('EXPO_ACCESS_TOKEN')}"
    ok, errores, borrar = 0, [], []
    for i in range(0, len(tokens), 100):          # Expo acepta hasta 100 mensajes por petición
        lote = tokens[i:i + 100]
        mensajes = [{"to": t, "title": aviso["titulo"], "body": aviso.get("cuerpo") or "", "sound": "default",
                     "priority": "high", "channelId": "default",
                     "data": {"aviso_id": aviso["id"], "tipo": aviso["tipo"], "anuncio_id": d.get("anuncio_id"),
                              "url": d.get("url")}} for t in lote]
        r = httpx.post(expo_url(), json=mensajes, headers=cabeceras, timeout=TIMEOUT)
        if r.status_code >= 300:
            raise ErrorCanal(f"expo: HTTP {r.status_code} {r.text[:200]}")
        for t, res in zip(lote, r.json().get("data", [])):
            if res.get("status") == "ok":
                ok += 1
            elif (res.get("details") or {}).get("error") == "DeviceNotRegistered":
                borrar.append(t)                   # app desinstalada: el token ya no vale
            else:
                errores.append(res.get("message") or "error")
    if borrar:
        with conn() as c:
            c.execute("delete from push_tokens where token = any(%s)", (borrar,))
    if errores and not ok:
        raise ErrorCanal(f"expo: {errores[0]}")
    return {"tokens_ok": ok, "tokens_borrados": len(borrar), "errores": len(errores)}


ENVIADORES = {"telegram": enviar_telegram, "ntfy": enviar_ntfy, "expo": enviar_expo}
