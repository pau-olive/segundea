"""Lee la respuesta del vendedor con reglas (sin IA).

`leer(texto, precio_pedido, oferta_actual)` devuelve:
    {"intencion": "pago_fuera"|"vendido"|"en_mano"|"acepta"|"rechaza"|"contraoferta"|"espera"
                  |"pregunta"|"info"|"desconocido",
     "cifra": float|None,          # cifra de la contraoferta
     "pregunta": str|None,         # tipo de pregunta que sabemos contestar ('pago','envio','porque','interes','estado')
     "senales": [...]}             # lo que ha casado, para depurar

La prioridad es fija: lo peligroso (pago fuera de Wallapop) gana a todo.
"""
import re
import unicodedata


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", t).strip()


# ── Pago fuera de Wallapop: SIEMPRE a humano y aviso de posible estafa ──
_PAGO_FUERA = [
    r"\bbizum\b", r"\bbizzum\b", r"\bbisum\b", r"transferencia", r"\biban\b", r"\bes\d{2}[ \d]{10,}",
    r"\bpaypal\b", r"western union", r"\bmoneygram\b", r"\bwhats?app\b", r"\bwasap\b", r"\bwhasap\b",
    r"\btelegram\b", r"\bsignal\b", r"fuera de (la )?(app|wallapop)", r"por fuera", r"sin (pasar por )?wallapop",
    r"\bmi (numero|movil|telefono|tlf|correo|email|mail)\b", r"\bescribeme al\b", r"\bllamame\b",
    r"https?://", r"\bwww\.", r"\b[\w.-]+\.(com|es|net|org|link|ly|io|me)\b", r"[\w.+-]+@[\w-]+\.\w+",
    r"\b[67]\d{2}[ .-]?\d{3}[ .-]?\d{3}\b", r"\b9\d{2}[ .-]?\d{3}[ .-]?\d{3}\b",
    r"pago (por )?adelantado", r"\bingreso\b", r"\bcuenta bancaria\b", r"\bcodigo de verificacion\b",
    r"\bverifica(r)? (tu|la) (cuenta|tarjeta)\b", r"\bdatos de (la )?tarjeta\b", r"\bseur\b.*\bpagas\b",
]
_VENDIDO = [r"\bvendid[oa]\b", r"\breservad[oa]\b", r"ya no (lo|la) tengo", r"ya se (lo|la) ha llevado",
            r"ya (esta|lo tengo) apalabrad[oa]", r"ya no (esta|lo vendo)", r"me (lo|la) quedo"]
_EN_MANO = [r"en mano", r"\bquedar\b", r"\bquedamos\b", r"en persona", r"\bpasate\b", r"pasar a (recogerl|buscarl)",
            r"\bven(te)? a (por|buscarl|recogerl)", r"\brecoger(lo|la)? (en|por) (mi|casa)\b", r"solo (entrega|recogida) en",
            r"no (hago|hare|quiero) envios?", r"no (lo )?envio", r"sin envio", r"\ben metro\b", r"\ben la estacion\b",
            r"\ben efectivo\b", r"\bcash\b", r"\bmetalico\b"]
_ACEPTA = [r"^(ok|okey|vale|venga|dale|hecho|trato|perfecto|genial|de acuerdo|acepto|si|sip|claro|va|bueno vale|ok vale)\b",
           r"\btrato hecho\b", r"\bacepto\b", r"\bte lo dejo\b(?! en)", r"\bte la dejo\b(?! en)", r"\bes tuy[oa]\b",
           r"\bpara ti\b", r"\bme parece bien\b", r"\bcerramos\b", r"\bhazme la (compra|oferta)\b", r"\bmandame la oferta\b",
           r"\bte acepto\b", r"\btuyo\b", r"\bsin problema\b"]
_RECHAZA = [r"^no\b", r"\bno bajo\b", r"\bno lo bajo\b", r"\bprecio (es )?fijo\b", r"\bno (es )?negociable\b",
            r"\bno acepto\b", r"\b(muy|demasiado) (poco|bajo)\b", r"\bni de broma\b", r"\bimposible\b",
            r"\bno rebajo\b", r"\bno me interesa\b", r"\bno puedo bajar\b", r"\bes (una )?miseria\b",
            r"\bque (va|dices)\b", r"\bni hablar\b", r"\blo siento\b", r"\bno gracias\b", r"\bno,? gracias\b",
            r"\bno lo dejo (a|por) menos\b", r"\bno me sale\b", r"\bregalado\b"]
_ESPERA = [r"lo pienso", r"me lo pienso", r"ya te (digo|dire|contesto)", r"luego te (digo|contesto)",
           r"dejame pensar", r"te digo (algo|mas tarde|luego|manana)", r"esta tarde te", r"\bmanana te\b",
           r"tengo (mas|otras) ofertas", r"lo consulto", r"dame un rato"]
_CONTRA_PISTAS = [r"\bpor\s+\d", r"\ben\s+\d", r"\bminimo\b", r"\bmenos de\b", r"\blo dejo\b", r"\bte lo dejo en\b",
                  r"\bultimo precio\b", r"\b\d+\s*(€|e|eur|euros|pavos|napos)\b", r"\b\d+\s*y (es|te lo)\b",
                  r"\bpodria(mos)?\b", r"\bque tal\b", r"\bsi me das\b", r"\bdame\b", r"\bpuedo dejar"]
# Preguntas que el bot sabe contestar
_PREG_SABE = {
    "pago": [r"como (me |lo |me lo )?(pagas|pagarias|pagaras|harias el pago)", r"como seria el pago", r"forma de pago", r"\bpagas\b"],
    "envio": [r"\benvio\b", r"\benvias\b", r"lo (mando|envio)", r"\bcorreos\b", r"\bpunto de recogida\b", r"\bmensajer"],
    "porque": [r"por ?que (tan|tanto|ese|eso|tan poco)", r"de donde sacas", r"\bcomo tan poco\b", r"\bpoco no\b"],
    "interes": [r"sigues interesad", r"te interesa (aun|todavia)", r"lo quieres\?", r"lo sigues queriendo"],
    "hora": [r"cuando (lo )?(compras|pagas|haces la compra)", r"\bhoy\??$", r"para cuando"],
}
# Palabras que delatan cantidades que NO son precio
_NO_PRECIO = re.compile(r"^\s*(%|gb|tb|mb|mah|hz|horas|h\b|anos|meses|dias|mandos?|juegos?|piezas|minifig|uds|unidades|x\b|pulgadas|\")")
_NUM = re.compile(r"(\d{1,5}(?:[.,]\d{1,2})?)")


def _casa(patrones, t) -> list[str]:
    return [p for p in patrones if re.search(p, t)]


def cifras_precio(t: str, precio_pedido: float | None) -> list[float]:
    """Números del texto que pueden ser un precio (no capacidades, porcentajes, modelos de Lego...)."""
    salida = []
    for m in _NUM.finditer(t):
        resto = t[m.end():m.end() + 10]
        antes = t[max(0, m.start() - 12):m.start()]
        if _NO_PRECIO.match(resto) or re.search(r"\b(bateria|salud|iphone|ps|galaxy|s|ref|set|modelo|lego|serie|series)\s*$", antes):
            continue
        if re.search(r"\d[ .-]?$", antes):     # parte de un número más largo (teléfono)
            continue
        try:
            v = float(m.group(1).replace(",", "."))
        except ValueError:
            continue
        if precio_pedido:
            if not (0.25 * float(precio_pedido) <= v <= 1.6 * float(precio_pedido)):
                continue
        elif not (5 <= v <= 5000):
            continue
        salida.append(v)
    return salida


def leer(texto: str, precio_pedido: float | None = None, oferta_actual: float | None = None) -> dict:
    t = normalizar(texto)
    r = {"intencion": "desconocido", "cifra": None, "pregunta": None, "senales": []}
    if not t:
        return r

    s = _casa(_PAGO_FUERA, t)
    if s:
        return {**r, "intencion": "pago_fuera", "senales": s}
    s = _casa(_VENDIDO, t)
    if s and not re.search(r"no (esta|lo tengo) (vendido|reservado)", t):
        return {**r, "intencion": "vendido", "senales": s}
    s = _casa(_EN_MANO, t)
    if s:
        return {**r, "intencion": "en_mano", "senales": s}

    cifras = cifras_precio(t, precio_pedido)
    acepta = _casa(_ACEPTA, t)
    rechaza = _casa(_RECHAZA, t)
    pistas = _casa(_CONTRA_PISTAS, t)

    if cifras:
        cifra = cifras[-1]
        # "vale, 150" cuando ofrecimos 150 = acepta; si dice otra cifra = contraoferta
        if oferta_actual is not None and abs(cifra - float(oferta_actual)) < 0.5 and not rechaza:
            return {**r, "intencion": "acepta", "cifra": cifra, "senales": acepta + ["cifra=oferta"]}
        if pistas or acepta or rechaza or len(t) < 40:
            return {**r, "intencion": "contraoferta", "cifra": cifra, "senales": pistas or ["cifra"]}

    if rechaza and not (acepta and not re.match(r"^no\b", t)):
        return {**r, "intencion": "rechaza", "senales": rechaza}
    if acepta and "?" not in t:
        return {**r, "intencion": "acepta", "senales": acepta}

    s = _casa(_ESPERA, t)
    if s:
        return {**r, "intencion": "espera", "senales": s}

    for clave, pats in _PREG_SABE.items():
        if _casa(pats, t) and "?" in texto:
            return {**r, "intencion": "pregunta", "pregunta": clave, "senales": [clave]}
    if "?" in texto:
        return {**r, "intencion": "pregunta", "pregunta": None, "senales": ["?"]}
    if acepta:
        return {**r, "intencion": "acepta", "senales": acepta}
    return {**r, "intencion": "info", "senales": []}
