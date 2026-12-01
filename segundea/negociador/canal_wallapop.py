"""Canal real de Wallapop: sesión, enviar mensajes y leer respuestas con un navegador propio.

Modos (`ajustes.negociador_modo`):
  'borrador'  → no se toca Wallapop (por defecto).
  'aprobado'  → solo se envía lo que Pau aprobó (visto bueno) o escribió él; las respuestas se leen solas.
  'auto'      → el bot envía solo sus mensajes (salvo los que piden a Pau: humano, cerrada).

Topes duros (siempre, en cualquier modo): horario 9-22 h España, `mensajes_hora` (20), `chats_nuevos_dia`,
pausas aleatorias. Ante captcha, aviso de cuenta, bloqueo, falta de sesión o cualquier cosa rara:
`limitador.frenar('wallapop_chat', …)` (con aviso a Pau) y NO se reintenta solo: se reanuda con
`reanudar()` / POST /api/wallapop/reanudar.
"""
import json
import logging
import os
import random
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

from ..db import ajuste, conn, poner_ajuste
from . import navegador, ritmo
from . import selectores as S

log = logging.getLogger("segundea.negociador.canal")

CLAVE = "wallapop_chat"
BASE = os.environ.get("WALLAPOP_WEB", "https://es.wallapop.com")
HORA_INICIO, HORA_FIN = 9, 22
FRENO_MIN = 60 * 24 * 30          # «no reintentar solo»: freno de 30 días hasta que Pau lo quite
MAX_ENVIOS_VUELTA = 3
COOKIES_SESION = ("accessToken", "refreshToken", "access_token")

# Nunca sale un mensaje nuestro con esto (por si un borrador o un texto de Pau lo llevara)
_PROHIBIDO = re.compile(r"bizum|whats ?app|telegram|transferencia|\biban\b|paypal|https?://|www\.|"
                        r"[\w.+-]+@[\w-]+\.\w+|\b[679]\d{2}[ .-]?\d{3}[ .-]?\d{3}\b", re.I)


class CanalFrenado(Exception):
    """Freno activo (o recién puesto): no se toca Wallapop hasta que Pau lo quite."""


class FueraDeTopes(Exception):
    """Fuera de horario o tope alcanzado: no es un error, se intenta en otra vuelta."""


class NoEnviado(Exception):
    """El mensaje no salió (y ya se ha frenado el canal)."""


def url_base() -> str:
    return os.environ.get("WALLAPOP_WEB", BASE).rstrip("/")


# ───────────────────────── freno ─────────────────────────
def _asegurar_fila() -> None:
    with conn() as c:
        c.execute("""insert into limitador (clave, tokens, capacidad, por_segundo) values (%s, 2, 2, 0.02)
                     on conflict do nothing""", (CLAVE,))


def frenado() -> str | None:
    """Hasta cuándo está frenado el canal (ISO) o None."""
    with conn() as c:
        r = c.execute("select pausado_hasta from limitador where clave=%s and pausado_hasta > now()",
                      (CLAVE,)).fetchone()
    return r["pausado_hasta"].isoformat() if r else None


def frenar(motivo: str, nav=None) -> None:
    """Freno largo + aviso a Pau (lo pone limitador.frenar). Guarda captura si hay navegador."""
    from ..limitador import frenar as frenar_limitador
    captura = nav.captura("freno-" + motivo[:30], siempre=True) if nav else None
    _asegurar_fila()
    texto = f"{motivo}. No se reintenta solo: revisa y reanuda con POST /api/wallapop/reanudar."
    if captura:
        texto += f" Captura: {captura}"
    frenar_limitador(CLAVE, FRENO_MIN, texto)
    log.warning("canal frenado: %s", motivo)


def reanudar() -> None:
    with conn() as c:
        c.execute("update limitador set pausado_hasta=null where clave=%s", (CLAVE,))


def _no_frenado() -> None:
    f = frenado()
    if f:
        raise CanalFrenado(f"canal de Wallapop frenado hasta {f}")


def comprobar_problemas(nav, paso: str) -> None:
    """Captcha / aviso de cuenta / bloqueo → freno y excepción."""
    for clave, motivo in (("captcha", "Wallapop muestra un captcha"),
                          ("cuenta_problema", "Wallapop avisa de un problema con la cuenta")):
        if S.buscar(nav.page, clave):
            frenar(f"{motivo} ({paso})", nav)
            raise CanalFrenado(motivo)


def ir(nav, url: str) -> None:
    """Navega esperando al DOM. Si se agota el tiempo (servidor de casa muy cargado o red lenta)
    se reintenta una vez con más margen; el segundo fallo sí sube."""
    from playwright.sync_api import TimeoutError as TiempoAgotado
    try:
        nav.page.goto(url, wait_until="domcontentloaded")
    except TiempoAgotado:
        log.warning("la página tardó demasiado, reintento: %s", url)
        nav.pausa(3, 6)
        nav.page.goto(url, wait_until="domcontentloaded", timeout=120000)


def _aceptar_cookies(nav) -> None:
    b = S.buscar(nav.page, "aceptar_cookies", 4000)
    if b:
        nav.clic(b)
        nav.pausa(0.5, 1.2)


# ───────────────────────── topes ─────────────────────────
def en_horario(momento: datetime | None = None) -> bool:
    h = (momento or ritmo.ahora()).astimezone(ritmo.ESPANA).hour
    return HORA_INICIO <= h < HORA_FIN


def enviados_ultima_hora() -> int:
    with conn() as c:
        return c.execute("""select count(*) n from negociaciones n, jsonb_array_elements(n.mensajes) m
                            where m->>'canal' = 'wallapop' and (m->>'enviado_en')::timestamptz > now() - interval '1 hour'
                         """).fetchone()["n"]


def chats_abiertos_hoy() -> int:
    with conn() as c:
        return c.execute("""select count(*) n from negociaciones
                            where (datos->>'chat_abierto_en')::timestamptz >= %s""",
                         (datetime.combine(ritmo.ahora().date(), datetime.min.time(), ritmo.ESPANA),)).fetchone()["n"]


def comprobar_topes(nuevo_chat: bool) -> None:
    if not en_horario():
        raise FueraDeTopes("fuera del horario 9-22 h")
    if enviados_ultima_hora() >= int(ajuste("mensajes_hora", 20) or 20):
        raise FueraDeTopes("tope de mensajes por hora")
    if nuevo_chat and chats_abiertos_hoy() >= int(ajuste("chats_nuevos_dia", 15) or 15):
        raise FueraDeTopes("tope de chats nuevos por día")


# ───────────────────────── sesión ─────────────────────────
def _tiene_cookie_sesion(nav) -> bool:
    return any(c["name"] in COOKIES_SESION and "wallapop" in c.get("domain", "") for c in nav.contexto.cookies())


def sesion_ok(nav=None) -> bool:
    """¿Hay sesión válida? Abre la bandeja de chats y mira que no pida iniciar sesión."""
    if nav is None:
        with navegador.abrir() as n:
            return sesion_ok(n)
    ir(nav, url_base() + "/app/chat")
    nav.pausa(2, 4)
    _aceptar_cookies(nav)
    nav.captura("sesion_ok")
    if _sin_sesion(nav):
        return False
    return bool(S.buscar(nav.page, "sesion_iniciada", 8000))


def _sin_sesion(nav) -> bool:
    """La web pide entrar: página de login, ventana de login o el botón «Regístrate o inicia sesión» arriba."""
    pg = nav.page
    # visto 9/11/2026: sin sesión, /app/chat redirige a /auth/onboarding?redirectUrl=…
    return bool(re.search(r"/login|/auth/", pg.url)) or bool(S.buscar(pg, "pide_login") or S.buscar(pg, "abrir_login"))


def leer_cookies(origen) -> list[dict]:
    """Cookies exportadas (JSON de Cookie-Editor / EditThisCookie, o cookies.txt de Netscape) → Playwright."""
    if isinstance(origen, (str, Path)) and Path(origen).exists():
        origen = Path(origen).read_text()
    if isinstance(origen, str):
        t = origen.strip()
        if t.startswith("[") or t.startswith("{"):
            origen = json.loads(t)
            if isinstance(origen, dict):
                origen = origen.get("cookies", [])
        else:                                  # Netscape: dominio, flag, ruta, segura, caduca, nombre, valor
            filas = []
            for linea in t.splitlines():
                if not linea.strip() or (linea.startswith("#") and not linea.startswith("#HttpOnly_")):
                    continue
                http_only = linea.startswith("#HttpOnly_")
                p = linea.removeprefix("#HttpOnly_").split("\t")
                if len(p) >= 7:
                    filas.append({"domain": p[0], "path": p[2], "secure": p[3].upper() == "TRUE",
                                  "expirationDate": float(p[4] or 0), "name": p[5], "value": p[6],
                                  "httpOnly": http_only})
            origen = filas
    salida = []
    for c in origen:
        dominio = c.get("domain") or ""
        if "wallapop" not in dominio:
            continue
        ss = str(c.get("sameSite") or "Lax").lower()
        ss = {"no_restriction": "None", "none": "None", "strict": "Strict"}.get(ss, "Lax")
        k = {"name": c["name"], "value": c["value"], "domain": dominio, "path": c.get("path") or "/",
             "secure": bool(c.get("secure")) or ss == "None", "httpOnly": bool(c.get("httpOnly")), "sameSite": ss}
        caduca = c.get("expirationDate") or c.get("expires")
        # las de sesión (sin caducidad) Chromium no las guarda al cerrar el perfil: se les da 30 días
        k["expires"] = float(caduca) if caduca and float(caduca) > 0 else time.time() + 30 * 86400
        salida.append(k)
    return salida


def importar_cookies(origen, nav=None) -> int:
    """Variante (b): mete en el perfil las cookies de un navegador donde Pau ya tenga la sesión."""
    cookies = leer_cookies(origen)
    if not cookies:
        raise ValueError("no hay cookies de wallapop en lo importado")
    if nav is None:
        with navegador.abrir() as n:
            return importar_cookies(cookies, n)
    nav.contexto.add_cookies(cookies)
    navegador.guardar_sesion(nav)
    return len(cookies)


def _esperar_codigo(minutos: int) -> str | None:
    """Pau mete el código con POST /api/wallapop/codigo (ajuste wallapop_codigo)."""
    fin = time.monotonic() + minutos * 60
    while time.monotonic() < fin:
        codigo = str(ajuste("wallapop_codigo", "") or "").strip()
        if codigo:
            poner_ajuste("wallapop_codigo", "")
            return codigo
        time.sleep(5)
    return None


def iniciar_sesion(email: str | None = None, password: str | None = None, cookies=None,
                   espera_codigo_min: int = 15, diagnostico: bool = True) -> bool:
    """Deja el perfil con sesión. (b) si se pasan `cookies`, las importa; (a) si no, email+contraseña
    (de los argumentos o de WALLAPOP_EMAIL / WALLAPOP_PASSWORD del .env, nunca de la base)."""
    _no_frenado()
    with navegador.abrir(diagnostico=diagnostico) as nav:
        if cookies is not None:
            importar_cookies(cookies, nav)
            ok = sesion_ok(nav)
            if not ok:
                frenar("las cookies importadas no dan sesión", nav)
            return ok
        email = email or os.environ.get("WALLAPOP_EMAIL", "")
        password = password or os.environ.get("WALLAPOP_PASSWORD", "")
        if not email or not password:
            raise ValueError("faltan WALLAPOP_EMAIL / WALLAPOP_PASSWORD")
        pg = nav.page
        ir(nav, url_base() + "/")
        nav.pausa(2, 4)
        _aceptar_cookies(nav)
        comprobar_problemas(nav, "portada")
        for clave in ("abrir_login", "login_con_email"):
            b = S.buscar(pg, clave, 8000)
            if b:
                nav.clic(b)
                nav.pausa(1, 2.5)
            nav.captura(clave)
        campo = S.buscar(pg, "campo_email", 10000)
        if not campo:
            frenar("no encuentro el formulario de inicio de sesión", nav)
            return False
        nav.escribir(campo, email)
        nav.pausa(0.6, 1.5)
        clave_campo = S.buscar(pg, "campo_password", 8000)
        if not clave_campo:                     # formulario en dos pasos
            b = S.buscar(pg, "boton_entrar", 3000)
            if b:
                nav.clic(b)
            clave_campo = S.buscar(pg, "campo_password", 10000)
        if not clave_campo:
            frenar("no encuentro el campo de contraseña", nav)
            return False
        nav.escribir(clave_campo, password)
        nav.pausa(0.8, 2)
        nav.captura("formulario")
        b = S.buscar(pg, "boton_entrar", 5000)
        nav.clic(b) if b else clave_campo.press("Enter")
        nav.pausa(4, 7)
        comprobar_problemas(nav, "tras entrar")
        if S.buscar(pg, "pide_codigo", 5000) or S.buscar(pg, "campo_codigo"):
            poner_ajuste("wallapop_codigo", "")
            from ..salud import aviso_sistema
            aviso_sistema("Wallapop pide un código", "Wallapop ha enviado un código de verificación. "
                          "Mételo con POST /api/wallapop/codigo {\"codigo\": \"…\"} en los próximos "
                          f"{espera_codigo_min} min.", tipo="sistema", motivo="wallapop_codigo")
            codigo = _esperar_codigo(espera_codigo_min)
            if not codigo:
                frenar("no llegó el código de verificación a tiempo", nav)
                return False
            campo = S.buscar(pg, "campo_codigo", 5000)
            if not campo:
                frenar("no encuentro dónde poner el código", nav)
                return False
            nav.escribir(campo, codigo)
            b = S.buscar(pg, "boton_entrar", 3000)
            nav.clic(b) if b else campo.press("Enter")
            nav.pausa(4, 7)
            comprobar_problemas(nav, "tras el código")
        ok = sesion_ok(nav)
        if ok:
            navegador.guardar_sesion(nav)
        else:
            frenar("el inicio de sesión no ha funcionado", nav)
        return ok


# ───────────────────────── enviar ─────────────────────────
def _anuncio_url(anuncio_id: str) -> str:
    with conn() as c:
        r = c.execute("select url, item_id from anuncios where id=%s", (anuncio_id,)).fetchone()
    if not r:
        raise ValueError(f"no existe el anuncio {anuncio_id}")
    url = r["url"] or f"/item/{r['item_id']}"
    if url.startswith("https://es.wallapop.com"):
        url = url.removeprefix("https://es.wallapop.com")
    return url if url.startswith("http") else url_base() + url


def _item_id(anuncio_id: str) -> str | None:
    with conn() as c:
        r = c.execute("select item_id, plataforma from anuncios where id=%s", (anuncio_id,)).fetchone()
    return r["item_id"] if r and r["plataforma"] == "wallapop" else None


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def enviar(anuncio_id: str | None, texto: str, nav=None, nuevo_chat: bool = False,
           conversacion_id: str | None = None) -> dict:
    """Envía `texto` a ritmo humano y confirma que el mensaje aparece en el chat.
    - Con `anuncio_id`: abre el anuncio y pulsa «Chat» (comprar: primer mensaje o seguir el chat).
    - Con `conversacion_id`: abre esa conversación de la bandeja y responde (p. ej. a un comprador de lo nuestro).
    Lanza CanalFrenado / FueraDeTopes / NoEnviado. Devuelve {"ok": True, "url_chat": .., "captura": ..}."""
    if not (anuncio_id or conversacion_id):
        raise ValueError("hace falta anuncio_id o conversacion_id")
    _no_frenado()
    if _PROHIBIDO.search(texto or ""):
        raise NoEnviado("el texto lleva algo prohibido (pago fuera, teléfono, enlace…)")
    comprobar_topes(nuevo_chat and not conversacion_id)
    if nav is None:
        with navegador.abrir() as n:
            return enviar(anuncio_id, texto, n, nuevo_chat, conversacion_id)
    caja = _abrir_conversacion(nav, conversacion_id) if conversacion_id else _abrir_chat_anuncio(nav, anuncio_id)
    return _escribir_y_confirmar(nav, caja, texto)


def _abrir_conversacion(nav, conversacion_id: str):
    pg = nav.page
    ir(nav, url_base() + S.URL_CONVERSACION.format(id=conversacion_id))
    nav.pausa(2, 4)
    _aceptar_cookies(nav)
    nav.captura("conversacion")
    comprobar_problemas(nav, "conversación")
    if _sin_sesion(nav):
        frenar("Wallapop pide iniciar sesión: la sesión no vale o ha caducado", nav)
        raise NoEnviado("sin sesión")
    caja = S.buscar(pg, "caja_mensaje", 20000)
    if not caja:
        frenar(f"no encuentro la caja de mensaje en la conversación {conversacion_id}", nav)
        raise NoEnviado("sin caja de mensaje")
    return caja


def _abrir_chat_anuncio(nav, anuncio_id: str):
    pg = nav.page
    ir(nav, _anuncio_url(anuncio_id))
    nav.pausa(2, 5)
    _aceptar_cookies(nav)
    nav.captura("anuncio")
    comprobar_problemas(nav, "anuncio")
    if S.buscar(pg, "anuncio_no_disponible"):
        raise NoEnviado("el anuncio ya no está disponible")
    boton = S.buscar(pg, "boton_chat", 15000)
    if not boton:
        frenar("no encuentro el botón de chat en el anuncio (¿ha cambiado la web?)", nav)
        raise NoEnviado("sin botón de chat")
    nav.clic(boton)
    nav.pausa(2, 4)
    nav.captura("chat_abierto")
    comprobar_problemas(nav, "chat")
    if _sin_sesion(nav):
        frenar("Wallapop pide iniciar sesión: la sesión no vale o ha caducado", nav)
        raise NoEnviado("sin sesión")
    caja = S.buscar(pg, "caja_mensaje", 20000)
    item_id = _item_id(anuncio_id)
    if not caja and item_id and "/app/chat" not in pg.url:
        # plan B (sin verificar con sesión): abrir el chat del anuncio directamente
        ir(nav, url_base() + S.URL_CHAT_ANUNCIO.format(item_id=item_id))
        nav.pausa(2, 4)
        comprobar_problemas(nav, "chat directo")
        caja = S.buscar(pg, "caja_mensaje", 15000)
    if not caja:
        frenar("no encuentro la caja de mensaje del chat", nav)
        raise NoEnviado("sin caja de mensaje")
    return caja


def _escribir_y_confirmar(nav, caja, texto: str) -> dict:
    pg = nav.page
    nav.escribir(caja, texto)
    nav.pausa(0.8, 2.5)
    nav.captura("escrito")
    b = S.buscar(pg, "boton_enviar", 3000)
    nav.clic(b) if b else caja.press("Enter")
    # confirmar: la burbuja con el texto aparece
    trozo = _norm(texto)[:40]
    fin = time.monotonic() + 20 * max(navegador.factor(), 0.15)
    visto = False
    while time.monotonic() < fin and not visto:
        pg.wait_for_timeout(500)
        burbujas = S.todos(pg, "mensaje")
        visto = any(trozo in _norm(x.inner_text()) for x in burbujas[-6:])
    nav.captura("enviado")
    comprobar_problemas(nav, "tras enviar")
    if not visto:
        frenar("no se ve el mensaje enviado en el chat", nav)
        raise NoEnviado("sin confirmar")
    return {"ok": True, "url_chat": pg.url, "conversacion_id": conversacion_de_url(pg.url),
            "captura": nav.pasos[-1] if nav.pasos else None}


# ───────────────────────── leer ─────────────────────────
def conversacion_de_url(url: str | None) -> str | None:
    """Id de conversación en la URL del chat (?conversationId=… / ?conversationHash=… / /app/chat/<id>)."""
    if not url:
        return None
    m = re.search(r"[?&](?:conversationId|conversationHash|conversation)=([\w-]+)", url) or \
        re.search(r"/app/chat/([\w-]{6,})", url)
    return m.group(1) if m else None


def _ref_item(href: str | None) -> dict:
    """De un enlace al anuncio saca {"slug": .., "item_id": ..}."""
    if not href:
        return {}
    m = re.search(r"itemId=([A-Za-z0-9]+)", href)
    if m:
        return {"item_id": m.group(1)}
    m = re.search(r"/item/([^/?#]+)", href)
    return {"slug": m.group(1)} if m else {}


_JS_PROPIO = """(e, sel) => !!(e.matches(sel) || e.closest(sel) || e.querySelector(sel))"""


def _leer_bandeja(nav, max_conversaciones: int = 15) -> list[dict]:
    """Recorre la bandeja (primero las no leídas) y devuelve cada conversación con sus mensajes."""
    pg = nav.page
    api = []
    if nav.diagnostico:            # para escribir el lector de la API interna cuando haya sesión
        pg.on("response", lambda r: api.append(r.url) if re.search(r"conversation|instant-messaging|inbox", r.url) else None)
    ir(nav, url_base() + "/app/chat")
    nav.pausa(3, 5)
    _aceptar_cookies(nav)
    nav.captura("bandeja")
    comprobar_problemas(nav, "bandeja")
    if _sin_sesion(nav):
        frenar("Wallapop pide iniciar sesión al abrir la bandeja", nav)
        raise CanalFrenado("sin sesión")
    convs = S.todos(pg, "conversacion")
    no_leidas = [c for c in convs if c.evaluate(_JS_PROPIO, S.SELECTORES["conversacion_no_leida"][0][1])]
    orden = (no_leidas or convs)[:max_conversaciones]
    sel_propio = S.SELECTORES["mensaje_propio"][0][1]
    salida = []
    for i, conv in enumerate(orden):
        nav.clic(conv)
        nav.pausa(1.5, 3.5)
        comprobar_problemas(nav, "conversación")
        enlace = S.buscar(pg, "enlace_anuncio_chat", 10000)
        href = enlace.get_attribute("href") if enlace else None
        mensajes = []
        for b in S.todos(pg, "mensaje"):
            txt = _norm(b.inner_text())
            if txt:
                mensajes.append({"texto": txt, "propio": bool(b.evaluate(_JS_PROPIO, sel_propio))})
        nav.captura(f"conversacion_{i}")
        salida.append({"url_anuncio": href, **_ref_item(href), "url_chat": pg.url,
                       "conversacion_id": conversacion_de_url(pg.url), "mensajes": mensajes})
    if api:
        (navegador.capturas_dir() / "api_bandeja.json").write_text(json.dumps(sorted(set(api)), indent=1))
    return salida


def _negociacion_de(c, conv: dict) -> dict | None:
    item_id, slug = conv.get("item_id"), conv.get("slug")
    if not (item_id or slug):
        return None
    return c.execute("""select n.id, n.mensajes, n.estado, n.anuncio_id from negociaciones n join anuncios a on a.id = n.anuncio_id
                        where (a.item_id = %(i)s or a.url like %(s)s or a.raw->>'web_slug' = %(sl)s)
                          and n.estado <> 'cancelada'
                        order by n.id desc limit 1""",
                     {"i": item_id or "-", "s": f"%/item/{slug}" if slug else "-", "sl": slug or "-"}).fetchone()


def nuevos_de_vendedores(conversaciones: list[dict]) -> list[dict]:
    """Los mensajes del vendedor posteriores a nuestro último mensaje que aún no están en la negociación.
    Varios seguidos se juntan en uno (una sola respuesta del bot)."""
    nuevos = []
    with conn() as c:
        for conv in conversaciones:
            neg = _negociacion_de(c, conv)
            if not neg:
                continue
            cola = _cola_ajena(conv)
            if not cola:
                continue
            ya = set()
            for m in neg["mensajes"] or []:
                if m.get("de") == "vendedor":     # lo guardado puede ser varios mensajes juntos
                    ya.add(_norm(m["texto"]))
                    ya.update(_norm(x) for x in m["texto"].splitlines())
            cola = [t for t in cola if _norm(t) not in ya]
            if cola:
                nuevos.append({"negociacion_id": neg["id"], "anuncio_id": neg["anuncio_id"],
                               "item_id": conv.get("item_id") or conv.get("slug"), "texto": "\n".join(cola),
                               "url_chat": conv.get("url_chat")})
    return nuevos


def _stock_de(c, conv: dict) -> dict | None:
    """¿Es un chat de NUESTRO anuncio? (item_id o url en stock.plataformas)."""
    item_id, slug = conv.get("item_id"), conv.get("slug")
    if not (item_id or slug):
        return None
    return c.execute("""select s.id from stock s, jsonb_array_elements(s.plataformas) p
                        where p->>'item_id' = %(i)s or p->>'url' like %(s)s
                        order by s.id desc limit 1""",
                     {"i": item_id or "-", "s": f"%/item/{slug}" if slug else "-"}).fetchone()


def _cola_ajena(conv: dict) -> list[str]:
    """Mensajes del otro desde nuestro último mensaje."""
    cola = []
    for m in conv["mensajes"]:
        cola = [] if m["propio"] else cola + [m["texto"]]
    return cola


def separar(conversaciones: list[dict]) -> tuple[list[dict], list[dict]]:
    """(de nuestros anuncios → atención, el resto → negociador)."""
    propias, ajenas = [], []
    with conn() as c:
        for conv in conversaciones:
            st = _stock_de(c, conv)
            if st:
                propias.append({**conv, "stock_id": st["id"]})
            else:
                ajenas.append(conv)
    return propias, ajenas


def mensajes_de_compradores(propias: list[dict]) -> list[dict]:
    """Lo que se pasa a atención: lo último que escribió cada comprador (atención descarta lo ya visto)."""
    salida = []
    for conv in propias:
        cola = _cola_ajena(conv)
        if cola:
            salida.append({"stock_id": conv["stock_id"], "conversacion_id": conv.get("conversacion_id"),
                           "item_id": conv.get("item_id") or conv.get("slug"), "url_chat": conv.get("url_chat"),
                           "texto": "\n".join(cola), "mensajes": conv["mensajes"]})
    return salida


def _a_atencion(mensajes: list[dict]) -> object:
    if not mensajes:
        return None
    import importlib
    atencion = importlib.import_module("segundea.atencion")
    if hasattr(atencion, "procesar"):
        return atencion.procesar(mensajes)
    return [atencion.responder(m["stock_id"], m["conversacion_id"], m["texto"]) for m in mensajes]


def leer_respuestas(nav=None, max_conversaciones: int = 15) -> list[dict]:
    """Lee la bandeja. Chats de NUESTROS anuncios (stock.plataformas) → `segundea.atencion`;
    el resto → su negociación (`siguiente_mensaje`, que deja la respuesta del bot en borrador).
    Devuelve lo nuevo de ambos, cada uno con "tipo": "compra" | "venta"."""
    _no_frenado()
    if not en_horario():
        raise FueraDeTopes("fuera del horario 9-22 h")
    if nav is None:
        with navegador.abrir() as n:
            return leer_respuestas(n, max_conversaciones)
    propias, ajenas = separar(_leer_bandeja(nav, max_conversaciones))
    nuevos = [{**n, "tipo": "compra"} for n in nuevos_de_vendedores(ajenas)]
    from .nucleo import siguiente_mensaje
    for n in nuevos:
        try:
            n["respuesta"] = siguiente_mensaje(n["negociacion_id"], n["texto"])
        except Exception as e:
            log.exception("siguiente_mensaje falló en %s", n["negociacion_id"])
            n["error"] = str(e)
    ventas = [{**m, "tipo": "venta"} for m in mensajes_de_compradores(propias)]
    if ventas:
        try:
            _a_atencion(ventas)
        except Exception as e:     # atención aún no está o falla: que no tumbe la lectura de compras
            log.exception("atención no pudo procesar %d mensajes", len(ventas))
            for v in ventas:
                v["error"] = str(e)
    return nuevos + ventas


# ───────────────────────── pendientes según el modo ─────────────────────────
def pendientes(modo: str, ahora: datetime | None = None) -> list[dict]:
    """Mensajes que tocaría enviar ya: [{"negociacion_id","anuncio_id","idx","texto","nuevo_chat"}]."""
    if modo not in ("aprobado", "auto"):
        return []
    ahora = ahora or ritmo.ahora()
    salida = []
    with conn() as c:
        negs = c.execute("""select id, anuncio_id, estado, mensajes, datos from negociaciones
                            where estado not in ('cancelada','perdida') order by actualizada_en""").fetchall()
    for n in negs:
        ms = n["mensajes"] or []
        ya_hay_chat = bool((n["datos"] or {}).get("chat_abierto_en")) or any(m.get("canal") == "wallapop" for m in ms)
        for i, m in enumerate(ms):
            if m.get("enviado") or m.get("obsoleto") or m.get("de") not in ("bot", "pau"):
                continue
            prog = m.get("programado_para")
            if m["de"] == "bot" and prog and datetime.fromisoformat(prog) > ahora:
                continue
            vale = (m["de"] == "pau" or m.get("aprobado")) if modo == "aprobado" else \
                   (m["de"] == "pau" or m.get("aprobado") or n["estado"] not in ("humano", "cerrada"))
            if vale:
                salida.append({"negociacion_id": n["id"], "anuncio_id": n["anuncio_id"], "idx": i,
                               "texto": m["texto"], "nuevo_chat": not ya_hay_chat})
                break                          # de uno en uno por conversación y en orden
    return salida


def _marcar_enviado(neg_id: int, idx: int, nuevo_chat: bool) -> None:
    ahora = ritmo.ahora().isoformat(timespec="seconds")
    with conn() as c:
        c.execute("""update negociaciones set
                       mensajes = jsonb_set(mensajes, %s::text[], (mensajes -> %s::int) ||
                                  jsonb_build_object('enviado', true, 'enviado_en', %s::text, 'canal', 'wallapop')),
                       datos = case when %s then datos || jsonb_build_object('chat_abierto_en', %s::text) else datos end,
                       actualizada_en = now()
                     where id = %s""", ([str(idx)], idx, ahora, nuevo_chat, ahora, neg_id))


def ciclo(modo: str, nav=None, rng: random.Random | None = None) -> dict:
    """Una pasada del canal: envía lo pendiente (según modo y topes) y lee respuestas."""
    r = {"enviados": 0, "leidos": 0, "parado": None}
    if modo not in ("aprobado", "auto"):
        return r
    if frenado():
        r["parado"] = "frenado"
        return r
    if not en_horario():
        r["parado"] = "fuera de horario"
        return r
    if nav is None:
        with navegador.abrir() as n:
            return ciclo(modo, n, rng)
    rng = rng or random.Random()
    try:
        for p in pendientes(modo)[:MAX_ENVIOS_VUELTA]:
            enviar(p["anuncio_id"], p["texto"], nav, p["nuevo_chat"])
            _marcar_enviado(p["negociacion_id"], p["idx"], p["nuevo_chat"])
            r["enviados"] += 1
            nav.page.wait_for_timeout(int(rng.uniform(20, 90) * 1000 * navegador.factor()))
        # Respuestas a compradores de NUESTROS anuncios, con el mismo navegador (un solo perfil abierto a la vez)
        try:
            from ..atencion.nucleo import enviar_pendientes as enviar_atencion
            r["enviados_atencion"] = enviar_atencion(nav).get("enviados", 0)
        except ImportError:
            pass
        r["leidos"] = len(leer_respuestas(nav))
        navegador.guardar_sesion(nav)        # la web renueva tokens: que la copia no se quede vieja
    except FueraDeTopes as e:
        r["parado"] = str(e)
    except (CanalFrenado, NoEnviado) as e:
        r["parado"] = f"frenado: {e}"
    return r


# ───────────────────────── diagnóstico ─────────────────────────
def diagnostico(anuncio_id: str | None = None, url: str | None = None) -> dict:
    """Recorre los pasos SIN escribir ni enviar nada, con captura de cada uno en capturas/."""
    pasos = {}
    with navegador.abrir(diagnostico=True) as nav:
        pg = nav.page
        try:
            ir(nav, url_base() + "/")
            nav.pausa(2, 4)
            _aceptar_cookies(nav)
            pasos["portada"] = {"ok": True, "captura": nav.captura("portada")}
            pasos["sesion"] = {"ok": sesion_ok(nav), "captura": nav.pasos[-1] if nav.pasos else None}
            destino = url or (_anuncio_url(anuncio_id) if anuncio_id else None)
            if destino:
                ir(nav, destino)
                nav.pausa(2, 4)
                _aceptar_cookies(nav)
                pasos["anuncio"] = {"ok": True, "captura": nav.captura("anuncio"),
                                    "captcha": bool(S.buscar(pg, "captcha")),
                                    "no_disponible": bool(S.buscar(pg, "anuncio_no_disponible"))}
                b = S.buscar(pg, "boton_chat", 10000)
                pasos["boton_chat"] = {"ok": bool(b), "captura": nav.captura("boton_chat")}
                if b:
                    nav.clic(b)
                    nav.pausa(2, 4)
                    pasos["tras_chat"] = {"pide_login": _sin_sesion(nav),
                                          "caja_mensaje": bool(S.buscar(pg, "caja_mensaje")),
                                          "url": pg.url, "captura": nav.captura("tras_chat")}
        except Exception as e:
            pasos["error"] = {"ok": False, "error": str(e), "captura": nav.captura("error", siempre=True)}
    return pasos
