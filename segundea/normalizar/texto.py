"""Utilidades de texto para la normalización: pasar a minúsculas sin tildes, unir formas
habituales ("ps 5" → "ps5"), buscar con límites de palabra y detectar negaciones
("sin golpes ni arañazos", "no tiene drift")."""
import re
import unicodedata

_NUMEROS = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
            "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "par": 2}

# Sustituciones que unifican cómo escribe la gente los modelos (sobre texto ya sin tildes).
_UNIONES = [
    (r"\bplay\s*station\b", "playstation"),
    (r"\bplaystation\s*(\d)\b", r"ps\1"),
    (r"\bps\s+(\d)\b", r"ps\1"),
    (r"\bps-(\d)\b", r"ps\1"),
    (r"\bi\s*phone\b", "iphone"),
    (r"\bi\s*pad\b", "ipad"),
    (r"\bjoy\s*-?\s*cons?\b", "joycon"),
    (r"\bjoycons\b", "joycon"),
    (r"\bdual\s*-?\s*sense\b", "dualsense"),
    (r"\bdual\s*-?\s*shock\s*-?\s*4\b", "dualshock4"),
    (r"\bdual\s*-?\s*shock\b", "dualshock"),
    (r"\bsteam\s*-?\s*deck\b", "steamdeck"),
    (r"\bx\s*box\b", "xbox"),
    (r"\bseries\s*-?\s*([sx])\b", r"series \1"),
    (r"\bnintendo\s*switch\b", "nintendo switch"),
    (r"\bswitch\s*-?\s*2\b", "switch2"),
    (r"\bswitch\s*ii\b", "switch2"),
    (r"\bswicth\b", "switch"),
    (r"\bgalaxy\b", "galaxy"),
    (r"\bpro\s*max\b", "promax"),
    (r"\b(\d+)\s*(gb|gigas?|g)\b", r"\1gb"),
    (r"\b(\d+)\s*(tb|teras?)\b", r"\1tb"),
    (r"\bn\s*3ds\b", "new 3ds"),
    (r"\bnew\s*(2|3)ds\b", r"new \1ds"),
    (r"\b(2|3)\s*ds\b", r"\1ds"),
    (r"\b(2|3)dsxl\b", r"\1ds xl"),
    (r"\bll\b", "ll"),
]
_UNIONES = [(re.compile(p), r) for p, r in _UNIONES]


def sin_tildes(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def limpiar(s: str | None) -> str:
    """Minúsculas, sin tildes, sin emojis, signos raros a espacio; conserva + % / . , y dígitos."""
    s = sin_tildes((s or "").lower()).replace("ª", "a").replace("º", "o")
    s = re.sub(r"[^a-z0-9ñ+%/.,:;!?()\-\n ]+", " ", s)
    for pat, rep in _UNIONES:
        s = pat.sub(rep, s)
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def hay(patron: str, texto: str) -> bool:
    return re.search(patron, texto) is not None


# Palabras que niegan lo que viene detrás: "sin golpes", "ni un arañazo", "no tiene drift".
_NEGADORES = re.compile(r"\b(sin|ni|no|ningun|ninguna|ningunos|ningunas|nada (mas )?de|cero|libre de|nunca|"
                        r"exento de|anti|senza|privo|privi|priva|sans|zero|cap|libres? de|adios al?|"
                        # italiano / portugués / inglés: "non è rotto", "não está partido", "sem riscos", "not broken"
                        r"non|nessun[oa]?|mai|nao|sem|nenhum|nenhuma|nunca|not|without|never|jamais|aucun\w*)\b|\banti-?\s*$")
_CORTES = re.compile(r"[.;!?\n]|\bpero\b|\baunque\b|\bsalvo\b|\bexcepto\b|\bsolo\b|\bunica pega\b|"
                     r"\bma\b|\bbut\b|\bporem\b|\btranne\b|\beccetto\b|\bexceto\b|\bsauf\b")


# Tras una coma, lo que sigue sigue negado solo si es continuación de una lista ("sin golpes, rayas ni marcas"):
# justo la palabra negada, o con un "y/o/ni/ningún" delante. Si empieza otra cláusula ("sin marcas de uso, el
# face id no va": artículo, verbo...), la negación ya no llega (auditoría 12/11: salía grado A con Face ID roto).
_LISTA_TRAS_COMA = re.compile(r"^\s*((y|e|o|u|ni|tampoco|ningun\w*|nada de|ni un\w*|ni siquiera)\s+)*$")
VENTANA_NEGACION = 40      # caracteres hacia atrás como mucho; lo que de verdad acota es la cláusula (comas, "pero"...)


def negado(texto: str, inicio: int, ventana: int = VENTANA_NEGACION) -> bool:
    """¿La coincidencia que empieza en `inicio` está negada? Solo cuenta lo que la niega directamente:
    mira hacia atrás como mucho `ventana` caracteres y hasta un corte de cláusula (punto, punto y coma,
    "pero", ...). Una coma también corta, salvo que lo que va entre la coma y la coincidencia sea parte de
    una lista negada ("sin golpes, rayas ni marcas")."""
    trozo = texto[max(0, inicio - ventana):inicio]
    cortes = list(_CORTES.finditer(trozo))
    if cortes:
        trozo = trozo[cortes[-1].end():]
    coma = trozo.rfind(",")
    if coma >= 0 and not _LISTA_TRAS_COMA.match(trozo[coma + 1:]):
        trozo = trozo[coma + 1:]
    return _NEGADORES.search(trozo) is not None


def buscar_afirmado(patron: str | re.Pattern, texto: str, ventana: int = 40) -> re.Match | None:
    """Primera coincidencia de `patron` que NO esté negada."""
    pat = re.compile(patron) if isinstance(patron, str) else patron
    for m in pat.finditer(texto):
        if not negado(texto, m.start(), ventana):
            return m
    return None


def numero(s: str) -> int | None:
    s = s.strip()
    if s.isdigit():
        return int(s)
    return _NUMEROS.get(s)


NUM = r"(\d{1,2}|un|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)"
