"""Selectores de la web de Wallapop, TODOS aquí. Si Wallapop cambia la web, se arregla en este fichero.

Cada elemento tiene varios candidatos que se prueban en orden; vale el primero que esté visible:
    ("rol", "button", r"regex del nombre accesible")
    ("texto", r"regex del texto visible")
    ("aria", r"regex del aria-label")
    ("placeholder", r"regex del placeholder")
    ("css", "selector css")      ← Playwright atraviesa el shadow DOM abierto de los web components (walla-*)
"""
import re

# URLs del chat (la de conversación, sin verificar con sesión: revisar con diagnostico() al activar)
URL_CONVERSACION = "/app/chat?conversationId={id}"
URL_CHAT_ANUNCIO = "/app/chat?itemId={item_id}"

SELECTORES: dict[str, list[tuple]] = {
    # ── banner de cookies (Didomi / OneTrust) ──
    "aceptar_cookies": [
        ("css", "#onetrust-accept-btn-handler"),
        ("css", "#didomi-notice-agree-button"),
        ("rol", "button", r"^\s*(aceptar( todo| y cerrar)?|acepto|accept all)\s*$"),
    ],
    # ── ficha del anuncio ──
    "boton_chat": [
        # visto en la web real (9/11/2026): <walla-button text="Chat" size="large" button-subtype="brand">
        ("css", "walla-button[text='Chat'][size='large']"),
        ("css", "walla-button[text='Chat']"),
        ("css", "[data-testid='chat-button']"),
        ("css", "walla-button[data-testid*='chat' i]"),
        ("rol", "button", r"^\s*(chat|chatear|enviar mensaje|contactar)\s*$"),
        ("rol", "link", r"^\s*(chat|chatear|enviar mensaje|contactar)\s*$"),
        ("texto", r"^\s*(Chat|Chatear|Enviar mensaje)\s*$"),
        ("aria", r"(chat|mensaje)"),
    ],
    "anuncio_no_disponible": [
        ("texto", r"(este producto ya no está disponible|anuncio no disponible|ha sido vendido|no existe)"),
        ("texto", r"^\s*(Vendido|Reservado)\s*$"),
    ],
    # ── inicio de sesión ──
    "pide_login": [        # ventana de «inicia sesión» que sale al pulsar Chat sin sesión (la cabecera no cuenta)
        ("css", "[role='dialog']:has-text('inicia sesión'), [role='dialog']:has-text('Inicia sesión')"),
        ("css", "walla-modal:has-text('sesión'), tsl-login-modal, [data-testid*='login-modal' i]"),
        ("texto", r"(inicia sesión para (chatear|continuar|hablar)|necesitas (iniciar sesión|una cuenta))"),
    ],
    "abrir_login": [
        ("rol", "button", r"(regístrate o inicia sesión|iniciar sesión|inicia sesión)"),
        ("rol", "link", r"(regístrate o inicia sesión|iniciar sesión|inicia sesión)"),
        ("texto", r"^\s*(Regístrate o inicia sesión|Iniciar sesión)\s*$"),
    ],
    "login_con_email": [
        ("rol", "button", r"(continuar con (e-?mail|correo)|con tu e-?mail|inicia sesión con e-?mail)"),
        ("rol", "link", r"(continuar con (e-?mail|correo)|inicia sesión)"),
        ("texto", r"^\s*(Inicia sesión|Continuar con e-?mail)\s*$"),
    ],
    "campo_email": [
        ("css", "input[type='email']"),
        ("css", "input[name='email'], input[autocomplete='username']"),
        ("placeholder", r"(e-?mail|correo)"),
    ],
    "campo_password": [
        ("css", "input[type='password']"),
        ("placeholder", r"contraseña"),
    ],
    "boton_entrar": [
        ("css", "button[type='submit']"),
        ("rol", "button", r"^\s*(iniciar sesión|acceder|entrar|continuar)\s*$"),
    ],
    "campo_codigo": [
        ("css", "input[autocomplete='one-time-code']"),
        ("css", "input[name*='code' i], input[name*='codigo' i]"),
        ("placeholder", r"(código|code)"),
    ],
    "pide_codigo": [
        ("texto", r"(código de verificación|te hemos enviado un código|introduce el código|verifica tu identidad)"),
    ],
    "sesion_iniciada": [   # solo con sesión: avatar propio en la cabecera, enlace al buzón, bandeja de chats
        ("css", "header [data-testid*='avatar' i], header walla-avatar, header tsl-user-avatar"),
        ("rol", "link", r"^\s*(buzón|mensajes|tú)\s*$"),
        ("css", "[data-testid='inbox'], tsl-inbox, [data-testid*='inbox-conversation' i]"),
    ],
    # ── chat ──
    "caja_mensaje": [
        ("css", "textarea[data-testid='chat-input']"),
        ("css", "[data-testid*='message-input' i] textarea, [data-testid*='message-input' i] input"),
        ("placeholder", r"(escribe (un|tu) mensaje|mensaje)"),
        ("rol", "textbox", r"(mensaje|escribe)"),
        ("css", "textarea"),
    ],
    "boton_enviar": [
        ("css", "[data-testid='send-button'], button[type='submit'][aria-label*='nviar']"),
        ("rol", "button", r"^\s*enviar\s*$"),
        ("aria", r"^\s*enviar"),
    ],
    "mensaje_propio": [    # burbujas nuestras en la conversación abierta
        ("css", "[data-testid='message'][data-own='true'], .message--mine, .ChatMessage--own, [class*='message' i][class*='own' i]"),
    ],
    "mensaje": [           # cualquier burbuja de la conversación abierta
        ("css", "[data-testid='message'], [class*='ChatMessage' i], [class*='message-bubble' i]"),
    ],
    # ── bandeja ──
    "conversacion": [
        ("css", "[data-testid='conversation'], [data-testid*='inbox-conversation' i], tsl-inbox-conversation"),
        ("css", "a[href*='/app/chat?'], a[href*='conversationHash']"),
    ],
    "conversacion_no_leida": [
        ("css", "[data-testid='conversation'][data-unread='true'], [data-testid='unread-badge'], [class*='unread' i]"),
    ],
    "enlace_anuncio_chat": [   # tarjeta del producto dentro del chat
        ("css", "[data-testid='chat-item'] a[href*='/item/'], a[href*='/item/']"),
    ],
    # ── problemas (siempre frenan) ──
    "captcha": [
        ("css", "iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='captcha'], iframe[title*='captcha' i]"),
        ("css", "#px-captcha, [id*='captcha' i], .g-recaptcha, .h-captcha"),
        ("texto", r"(no soy un robot|verifica que eres humano|completa el captcha|confirma que eres una persona)"),
    ],
    "cuenta_problema": [
        ("texto", r"(cuenta (bloqueada|suspendida|desactivada)|hemos detectado (un )?(comportamiento|actividad) (inusual|sospechos))"),
        ("texto", r"(has superado el límite|demasiados mensajes|inténtalo más tarde|acceso denegado)"),
    ],
}


def _localizadores(page, cand):
    tipo = cand[0]
    if tipo == "css":
        return page.locator(cand[1])
    if tipo == "rol":
        return page.get_by_role(cand[1], name=re.compile(cand[2], re.I))
    if tipo == "texto":
        return page.get_by_text(re.compile(cand[1], re.I))
    if tipo == "aria":
        return page.get_by_label(re.compile(cand[1], re.I))
    if tipo == "placeholder":
        return page.get_by_placeholder(re.compile(cand[1], re.I))
    raise ValueError(f"tipo de selector desconocido: {tipo}")


def buscar(page, clave: str, timeout_ms: int = 0):
    """Primer localizador visible de `clave`, o None. Con timeout, reintenta hasta que aparezca."""
    fin = None
    while True:
        for cand in SELECTORES[clave]:
            try:
                loc = _localizadores(page, cand)
                n = loc.count()
                for i in range(min(n, 5)):
                    if loc.nth(i).is_visible():
                        return loc.nth(i)
            except Exception:
                continue
        if timeout_ms <= 0:
            return None
        import os
        import time
        # las pruebas aceleran las pausas, pero las esperas de elementos no bajan de la mitad:
        # con el servidor cargado una página tarda en pintar y se daría por «no está» lo que sí está
        escala = max(float(os.environ.get("SEGUNDEA_RITMO_FACTOR", "1")), 0.5)
        fin = fin or time.monotonic() + timeout_ms * escala / 1000
        if time.monotonic() >= fin:
            return None
        page.wait_for_timeout(400)


def todos(page, clave: str) -> list:
    """Todos los elementos visibles del primer candidato que encuentre alguno."""
    for cand in SELECTORES[clave]:
        try:
            loc = _localizadores(page, cand)
            n = loc.count()
            vis = [loc.nth(i) for i in range(n) if loc.nth(i).is_visible()]
            if vis:
                return vis
        except Exception:
            continue
    return []
