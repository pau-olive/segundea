"""Fase 1: preguntas de estado según nicho y producto, y lectura de las respuestas.

`elegir(nicho, titulo, extras, problemas)` → lista de ids de pregunta (2-3, lo más importante primero).
`texto_pregunta(id, rng)` → frase corta en español natural.
`evaluar(texto, ids)` → {"problemas":[{"id","efecto":"bajar"|"descartar"|"nota","pct","motivo"}],
                         "respondidas":[ids], "sin_responder":[ids], "criticas_sin_responder":[ids]}
"""
import re
from .lector import normalizar

# id → (variantes de la pregunta, crítica)
PREGUNTAS = {
    "funciona":      (["¿Funciona todo bien?", "¿Va todo perfecto, sin fallos?", "¿Funciona todo correctamente?",
                       "¿Tiene algún fallo o va bien?"], True),
    "drift":         (["¿Los mandos tienen drift?", "¿Algún joystick se mueve solo?", "¿Los sticks van bien, sin drift?"], False),
    "joycon_drift":  (["¿Los joycon tienen drift?", "¿Los joycon van bien o se mueven solos?"], False),
    "ruido":         (["¿Hace mucho ruido el ventilador?", "¿Es ruidosa o va silenciosa?", "¿Se calienta o hace ruido?"], False),
    "mandos":        (["¿Cuántos mandos lleva?", "¿Viene con mando?", "¿Incluye mando y cables?"], False),
    "cuenta":        (["¿Está la cuenta borrada / restaurada de fábrica?", "¿Has quitado ya tu cuenta de la consola?",
                       "¿Está reseteada, sin tu cuenta?"], False),
    "bateria":       (["¿Qué salud de batería marca?", "¿Cuánto tiene de salud la batería?", "¿Qué % de batería le marca en ajustes?"], False),
    "icloud":        (["¿Está libre de iCloud y de operador?", "¿Lo tienes ya fuera de tu iCloud y libre?",
                       "¿Está libre (sin iCloud ni operador)?"], True),
    "cuenta_movil":  (["¿Está libre y sin cuenta de Google?", "¿Está libre de operador y sin tu cuenta?"], True),
    "originales":    (["¿Pantalla y cámara son las originales? ¿Nunca lo han abierto?",
                       "¿Lleva todas las piezas originales (pantalla, batería, cámara)?",
                       "¿Lo han reparado alguna vez o es todo original?"], False),
    "factura":       (["¿Tienes la factura?", "¿Conservas el ticket o factura?"], False),
    "completo":      (["¿Está completo, con todas las piezas y minifiguras?", "¿Le falta alguna pieza?",
                       "¿Está entero, no falta nada?"], True),
    "instrucciones": (["¿Tiene las instrucciones?", "¿Conservas los manuales de instrucciones?"], False),
    "caja":          (["¿Tienes la caja?", "¿Viene con la caja original?"], False),
}

# Respuestas que sirven para varias preguntas a la vez
_TODO_BIEN = r"(todo (bien|perfecto|ok|correcto|genial|en orden)|perfecto estado|como nuevo|si a todo|funciona (todo|perfect|genial|bien|de lujo)|va (perfect|genial|bien|de lujo)|sin (ningun )?(problema|fallo)s?|ningun (fallo|problema))"
_GENERICAS = {"funciona", "drift", "joycon_drift", "ruido", "originales", "completo"}

# (patrón, efecto, pct, motivo) por pregunta. Las negaciones («sin drift») se miran antes en _POSITIVAS.
_NEGATIVAS = {
    "funciona": [(r"no (funciona|enciende|lee|va)\b|falla|se apaga|pantallazo|da error|no carga|para piezas|sin probar|no (lo )?he probado|mojad|le cayo agua", "descartar", 0, "no funciona bien")],
    "drift": [(r"drift|se mueve solo|se va (un poco|solo|hacia)|un poco de deriva", "bajar", 0.10, "mando con drift")],
    "joycon_drift": [(r"drift|se mueve solo|se va (un poco|solo|hacia)", "bajar", 0.10, "joycon con drift")],
    "ruido": [(r"(hace|algo de|un poco de|bastante) ruido|ruidos[ao]|se calienta|suena (el|mucho)|ventilador (suena|fuerte)", "bajar", 0.06, "ruido / calor")],
    "mandos": [(r"sin mandos?|no (incluye|lleva|tiene|viene con) mandos?|0 mandos|ningun mando|mando no", "bajar", 0.12, "sin mando")],
    "cuenta": [(r"no (la )?he (borrado|quitado|reseteado)|tiene (mi )?cuenta|no se (como )?(borrar|quitar)", "nota", 0, "cuenta sin borrar: pedir que la quite antes de enviar")],
    "icloud": [(r"(tiene|con) icloud|bloquead|no (esta )?libre|no (me )?se (la )?contrasena|cuenta de (mi )?(hijo|hija|empresa|trabajo)|perdid[oa]|robad", "descartar", 0, "iCloud/cuenta o bloqueo")],
    "cuenta_movil": [(r"(tiene|con) (cuenta|google)|bloquead|no (esta )?libre|frp", "descartar", 0, "cuenta o bloqueo")],
    "originales": [(r"rot[ao]|grieta|raja|face ?id no|no funciona (la camara|el face)", "descartar", 0, "pantalla rota / Face ID"),
                   (r"cambiad[ao]|no (es|son) original|reparad[ao]|compatible|generic[ao]|china|pieza desconocida|abierto", "bajar", 0.20, "piezas no originales")],
    "factura": [(r"sin factura|no (tengo|tiene|conservo|hay) (la )?(factura|ticket)", "bajar", 0.03, "sin factura")],
    "completo": [(r"faltan? (muchas|bastantes|varias|minifig|figuras|la mitad)|incomplet|no (esta|esta) completo", "bajar", 0.25, "faltan bastantes piezas"),
                 (r"falta(n)? (alguna|algunas|una|dos|tres|pocas|un par)|no se si (esta )?complet|creo que (esta )?complet", "bajar", 0.10, "puede faltar alguna pieza")],
    "instrucciones": [(r"sin (las )?instrucciones|no (tengo|tiene|hay|conservo) (las )?instrucciones|instrucciones no|instrucciones (las )?(tire|perdi)|(tire|perdi) las instrucciones", "bajar", 0.07, "sin instrucciones")],
    "caja": [(r"sin (la )?caja|no (tengo|tiene|hay|conservo) (la )?caja|caja no|caja (la )?(tire|perdi)|(tire|perdi) la caja", "bajar", 0.07, "sin caja")],
}
_POSITIVAS = {
    "funciona": r"funciona|va (bien|perfect|genial)|ningun fallo|sin fallos",
    "drift": r"(sin|nada de|cero|no tiene|no tienen|ni) drift|sticks? (van |va )?(bien|perfect)|no se mueve",
    "joycon_drift": r"(sin|nada de|cero|no tiene|no tienen|ni) drift|joycon (van |va )?(bien|perfect)",
    "ruido": r"(no hace|nada de|sin|ni) ruido|silencios[ao]|no se calienta",
    "mandos": r"\d+ mandos?|un mando|dos mandos|con (su )?mando|incluye mando|lleva mando|mando (y|original)",
    "cuenta": r"(borrad|reseteada|restaurad|formatead|sin (mi )?cuenta|de fabrica)",
    "icloud": r"\blibre\b|sin icloud|fuera de (mi )?icloud|desvinculad|restaurad|de fabrica",
    "cuenta_movil": r"\blibre\b|sin cuenta|restaurad|de fabrica",
    "originales": r"original|nunca (se ha |lo han )?abiert|nunca reparad",
    "factura": r"(con|tengo|si,? tengo|conservo) (la )?(factura|ticket)|factura si",
    "completo": r"complet|no (le )?falta (nada|ninguna)|todas las piezas|al 100",
    "instrucciones": r"(con|tiene|tengo|conservo) (las )?instrucciones|instrucciones si",
    "caja": r"(con|tiene|tengo|conservo) (la )?caja|caja (original|si)",
}


def tipo_producto(nicho: str | None, titulo: str) -> str:
    t = normalizar(titulo)
    if nicho == "moviles" or re.search(r"iphone|ipad|galaxy|pixel|xiaomi|redmi", t):
        return "iphone" if re.search(r"iphone|ipad", t) else "android"
    if nicho == "lego" or "lego" in t:
        return "lego"
    consola = re.search(r"consola|\bps[2345]\b|playstation|xbox|switch|steam ?deck|wii|3ds", t)
    if re.match(r"\s*(mando|dualsense|joy-?cons?|controller|gamepad)", t) or \
            (re.search(r"\bmando|dualsense|joy-?con|controller", t) and not consola):
        return "mando"
    if re.search(r"switch", t):
        return "switch"
    if re.search(r"steam deck|rog ally|legion go", t):
        return "portatil"
    return "consola"


_POR_TIPO = {
    "consola": ["funciona", "drift", "ruido", "mandos", "cuenta"],
    "switch": ["funciona", "joycon_drift", "cuenta"],
    "portatil": ["funciona", "drift", "ruido", "cuenta"],
    "mando": ["drift", "funciona"],
    "iphone": ["icloud", "bateria", "originales", "factura"],
    "android": ["cuenta_movil", "bateria", "originales", "factura"],
    "lego": ["completo", "instrucciones", "caja"],
}


def elegir(nicho: str | None, titulo: str, extras: dict | None = None, problemas: list | None = None,
           maximo_preguntas: int = 3) -> list[str]:
    """Preguntas que de verdad aportan: se quitan las que el anuncio ya contesta."""
    extras, problemas = extras or {}, problemas or []
    ids = list(_POR_TIPO[tipo_producto(nicho, titulo)])
    if extras.get("bateria"):
        ids = [i for i in ids if i != "bateria"]
    if extras.get("caja") is True:
        ids = [i for i in ids if i != "caja"]
    if extras.get("instrucciones") is True:
        ids = [i for i in ids if i != "instrucciones"]
    if extras.get("mandos"):
        ids = [i for i in ids if i != "mandos"]
    # la factura solo si hay sitio: es lo menos importante
    criticas = [i for i in ids if PREGUNTAS[i][1]]
    resto = [i for i in ids if not PREGUNTAS[i][1]]
    return (criticas + resto)[:maximo_preguntas]


def texto_pregunta(pid: str, rng) -> str:
    return rng.choice(PREGUNTAS[pid][0])


def _bateria(t: str):
    m = re.search(r"(\d{2,3})\s*%", t) or re.search(r"bateria[^\d]{0,20}(\d{2,3})\b", t) or re.search(r"\bal (\d{2})\b", t)
    if m:
        v = int(m.group(1))
        if 50 <= v <= 100:
            return v
    return None


def evaluar(texto: str, ids: list[str]) -> dict:
    t = normalizar(texto)
    problemas, respondidas = [], []
    todo_bien = bool(re.search(_TODO_BIEN, t))
    for pid in ids:
        if pid == "bateria":
            v = _bateria(t)
            if v is not None:
                respondidas.append(pid)
                if v < 80:
                    problemas.append({"id": pid, "efecto": "bajar", "pct": 0.12, "motivo": f"batería al {v} %"})
                elif v < 85:
                    problemas.append({"id": pid, "efecto": "bajar", "pct": 0.06, "motivo": f"batería al {v} %"})
            elif re.search(r"cambiad|nueva|no (lo )?se|no (me )?acuerdo", t) and "bateria" in t:
                respondidas.append(pid)
                if "no" in t and "se" in t:
                    problemas.append({"id": pid, "efecto": "bajar", "pct": 0.04, "motivo": "batería desconocida"})
            continue
        positiva = re.search(_POSITIVAS[pid], t)
        negativa = None
        for patron, efecto, pct, motivo in _NEGATIVAS.get(pid, []):
            if re.search(patron, t):
                # «sin drift» casa con «drift»: si la positiva lo explica, no es problema
                if positiva and efecto != "descartar" and re.search(r"(sin|nada de|cero|no tiene|no hace|ni) ", t):
                    continue
                if pid == "funciona" and positiva and not re.search(r"no (funciona|enciende|lee|va)\b|falla|se apaga|mojad|para piezas|sin probar", t):
                    continue
                negativa = {"id": pid, "efecto": efecto, "pct": pct, "motivo": motivo}
                break
        if negativa:
            problemas.append(negativa)
            respondidas.append(pid)
        elif positiva or (todo_bien and pid in _GENERICAS):
            respondidas.append(pid)
    sin = [i for i in ids if i not in respondidas]
    return {"problemas": problemas, "respondidas": respondidas, "sin_responder": sin,
            "criticas_sin_responder": [i for i in sin if PREGUNTAS[i][1]]}


def aplicar(maximo: float, problemas: list[dict], tope_bajada: float = 0.35) -> tuple[float | None, str | None]:
    """Nuevo máximo tras los problemas; (None, motivo) si hay que descartar."""
    for p in problemas:
        if p["efecto"] == "descartar":
            return None, p["motivo"]
    pct = sum(p["pct"] for p in problemas if p["efecto"] == "bajar")
    if pct > tope_bajada:
        return None, "demasiados detalles: " + ", ".join(p["motivo"] for p in problemas)
    return round(maximo * (1 - pct), 2), None
