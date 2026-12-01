"""Catálogo por reglas: del título (y si hace falta la descripción) saca el producto concreto
("ficha"): clave estable `nicho|marca|modelo|variante` y nombre legible.

Cada detector devuelve candidatos `Candidato(pos, producto)`, con `pos` = dónde empieza la mención
en el texto. Luego `nucleo` decide cuál es el producto principal (el primero que no sea una
referencia tipo "funda PARA iPhone 15") y si lo que va delante lo convierte en accesorio.
"""
import re
from dataclasses import dataclass, field

from .texto import hay

ALMACENAMIENTOS = {16, 32, 64, 128, 256, 512, 1024, 2048}


@dataclass
class Producto:
    nicho: str
    marca: str
    modelo: str
    variante: str | None
    nombre: str
    familia: str                     # 'consola', 'mando', 'movil', 'tablet', 'lego'
    atributos: dict = field(default_factory=dict)
    explicito: bool = True           # la variante sale del texto (no supuesta)
    suelo: float = 0                 # precio por debajo del cual algo huele raro

    @property
    def clave(self) -> str:
        if self.nicho == "lego":
            return f"lego|{self.modelo}"
        partes = [self.nicho, self.marca, self.modelo] + ([self.variante] if self.variante else [])
        return "|".join(partes)


@dataclass
class Candidato:
    pos: int
    producto: Producto


def almacenamiento_gb(t: str, minimo: int = 16) -> int | None:
    """Primera capacidad válida del texto: '12/256gb' → 256, '1tb' → 1024. Ignora RAM (<minimo)."""
    vals = []
    for m in re.finditer(r"\b(\d{1,4})\s*/\s*(\d{2,4})\s*gb\b|\b(\d{1,4})gb\b|\b([12])tb\b", t):
        if m.group(2):
            v = int(m.group(2))                           # 12/256gb
        elif m.group(3):
            v = int(m.group(3))
        else:
            v = int(m.group(4)) * 1024
        vals.append((m.start(), v))
    vals = [v for _, v in sorted(vals) if v in ALMACENAMIENTOS and v >= minimo]
    return vals[0] if vals else None


def _gb_txt(gb: int | None) -> str | None:
    if gb is None:
        return None
    return f"{gb // 1024}tb" if gb >= 1024 else f"{gb}gb"


def _gb_nombre(gb: int | None) -> str:
    if gb is None:
        return ""
    return f" {gb // 1024}TB" if gb >= 1024 else f" {gb}GB"


# ───────────────────────── Consolas ─────────────────────────

def _ps5(t: str) -> list[Candidato]:
    m = re.search(r"\bps5\b", t)
    if not m:
        return []
    cola = t[max(0, m.start() - 30): m.end() + 60]
    pro = hay(r"\bps5\s*\(?\s*pro\b|\bpro\s*\(?ps5|\bps5 pro\b", t) or hay(r"\bpro\b", cola) and not hay(r"\bmandos? pro|pro controller", cola)
    slim = hay(r"\bslim\b", t)
    # "digi" al final: Wallapop corta los títulos largos ("... PLAYSTATION 5 SLIM DIGI")
    digital = (hay(r"\bdigital\b|\bsin lector\b|\bsin disco\b|\bsin unidad\b|\bdigi$", t)
               and not hay(r"\bcon lector\b|\blector de discos?\b(?! no)|\bedicion (estandar|standard)\b", t))
    lector = hay(r"\blector\b|\bestandar\b|\bstandard\b|\bdisco\b|\bdisc\b", t)
    if pro:
        v, n, exp = "pro", "PS5 Pro", True
    elif slim and digital:
        v, n, exp = "slim-digital", "PS5 Slim Digital", True
    elif slim:
        v, n, exp = "slim", "PS5 Slim (con lector)", True
    elif digital:
        v, n, exp = "digital", "PS5 Digital", True
    else:
        v, n, exp = "estandar", "PS5 Estándar (con lector)", lector
    suelo = 300 if v == "pro" else 150
    return [Candidato(m.start(), Producto("consolas", "sony", "ps5", v, n, "consola", explicito=exp, suelo=suelo))]


# Variante dicha en la descripción (o en el modelo que elige el vendedor en Wallapop, «características») cuando
# el título es genérico: Wallapop pone «Consola PlayStation 5 (PS5)» y la descripción dice «PS5 Slim Digital».
# Auditoría 12/11: había PS5 digitales en la ficha «con lector» y Slim en la «Estándar».
_DIGITAL_DESC = (r"\b(edicion|version|modelo) digital\b|\bdigital edition\b|"
                 r"\b(ps5|playstation 5|consola)\s*(\(ps5\)\s*)?(slim\s*)?(\(ps5\)\s*)?digital\b|\bslim digital\b|"
                 r"\bsin (lector|unidad de disco|disco)\b|\bno (tiene|lleva) lector\b")
_LECTOR_DESC = r"\bcon lector\b|\blector de (discos?|blu-?ray)\b(?! no)|\b(edicion|version) (estandar|standard|con disco|disco)\b|\bcon disco\b(?! duro)"
_SLIM_DESC = r"\b(ps5|playstation 5)\s*(\(ps5\)\s*)?slim\b|\b(modelo|version) slim\b"


def ps5_con_lector_dicho(titulo: str, desc: str, modelo_wallapop: str | None = None) -> bool:
    """¿Algo (título, descripción o modelo de Wallapop) dice que la PS5 tiene lector de discos?"""
    return hay(r"\blector\b|\bestandar\b|\bstandard\b|\bdiscos?\b|\bdisc\b|\bdisquetera\b|\bblu-?ray\b|\bfat\b|"
               r"\bjuegos? (en )?fisicos?\b|\bcfi-?1[0-2]\d{2}a\b", titulo + "\n" + (modelo_wallapop or "")) or \
        hay(_LECTOR_DESC + r"|\blector\b(?! no)|\bdisco\b(?! duro)|\bdiscos\b|\bblu-?ray\b|\bjuegos? (en )?fisicos?\b|"
            r"\bcfi-?1[0-2]\d{2}a\b|\bversion (con )?disco\b", (desc or "")[:1500])


def refinar_variante(p: Producto, titulo: str, desc: str, modelo_wallapop: str | None = None) -> Producto:
    """Corrige la variante de PS5 / Xbox Series X cuando el título no la dice y la descripción (primeras
    líneas) o el modelo de Wallapop sí. Solo baja a la variante «inferior» (digital, slim) con frase explícita;
    nunca sube a Pro por la descripción («vendo porque me compré la PS5 Pro»)."""
    if p.nicho != "consolas" or p.familia != "consola":
        return p
    d = (modelo_wallapop or "") + "\n" + (desc or "")[:500]
    if p.modelo == "ps5" and p.variante != "pro":
        tit_lector = hay(r"\blector\b|\bestandar\b|\bstandard\b|\bdisco\b|\bdisc\b|\bdisquetera\b", titulo)
        tit_digital = p.variante in ("digital", "slim-digital")
        slim = p.variante in ("slim", "slim-digital") or (not hay(r"\bfat\b|\bprimera\b|\boriginal\b", titulo + " " + d)
                                                           and hay(_SLIM_DESC, d))
        digital = tit_digital or (not tit_lector and hay(_DIGITAL_DESC, d) and not hay(_LECTOR_DESC, d))
        v = ("slim-digital" if digital else "slim") if slim else ("digital" if digital else "estandar")
        if v != p.variante:
            nombres = {"slim-digital": "PS5 Slim Digital", "slim": "PS5 Slim (con lector)", "digital": "PS5 Digital",
                       "estandar": "PS5 Estándar (con lector)"}
            p.variante, p.nombre, p.explicito = v, nombres[v], True
    elif p.modelo == "switch" and p.variante == "generica":
        # la versión dicha en la descripción ("es la V2, la de la batería mejorada", "modelo HAC-001(-01)")
        v1 = hay(r"\bv1\b|\bversion 1\b|\bvulnerable\b|\bparcheable\b|\bhac-?001\b(?!\s*\(?-?01)|\bprimera (version|generacion)\b|\bxaw\d", d)
        v2 = hay(r"\bv2\b|\bversion 2\b|\bbateria mejorada\b|\bhac-?001\s*\(?-?01|\bxkw\d", d)
        if v1 != v2:
            p.variante, p.nombre, p.explicito = ("v1", "Nintendo Switch V1", True) if v1 else ("v2", "Nintendo Switch V2", True)
    elif p.modelo == "xbox-series-x" and p.variante == "estandar" and not hay(r"\blector\b|\bdisco\b", titulo):
        if hay(r"\b(edicion|version) digital\b|\bdigital edition\b|\bseries x digital\b|\ball-?digital\b|\bsin lector\b", d) \
                and not hay(_LECTOR_DESC, d):
            p.variante, p.nombre = "digital", "Xbox Series X Digital"
    return p


def _ps4(t: str) -> list[Candidato]:
    m = re.search(r"\bps4\b", t)
    if not m:
        return []
    if hay(r"\bps4\s*\(?\s*pro\b|\bpro\b", t[m.start(): m.end() + 40]) and not hay(r"mandos? pro", t):
        v, n = "pro", "PS4 Pro"
    elif hay(r"\bslim\b", t):
        v, n = "slim", "PS4 Slim"
    else:
        v, n = "normal", "PS4"
    return [Candidato(m.start(), Producto("consolas", "sony", "ps4", v, n, "consola", explicito=v != "normal", suelo=40))]


def _switch(t: str) -> list[Candidato]:
    m2 = re.search(r"\bswitch2\b", t)
    m = re.search(r"\bswitch\b", t)
    if m2 and hay(r"\b(gigabit|ethernet|puertos|usb|kvm|netgear)\b", t):
        m2 = None
    def _inicio(mm):                    # "nintendo switch": la mención empieza en "nintendo"
        return mm.start() - 9 if t[max(0, mm.start() - 9):mm.start()] == "nintendo " else mm.start()
    if m2 and (not m or m2.start() <= m.start() or not hay(r"\bswitch\s*(oled|lite|v[12])\b", t)):
        return [Candidato(_inicio(m2), Producto("consolas", "nintendo", "switch-2", "estandar", "Nintendo Switch 2",
                                               "consola", suelo=200))]
    if not m:
        return []
    if not hay(r"\bnintendo\b|\bconsola\b|\boled\b|\blite\b|\bjoycon\b|\bv[12]\b|\bhac-?001", t) or \
            hay(r"\b(gigabit|ethernet|puertos|usb|kvm|netgear|tp-?link|hdmi switch|red|router|cisco|ubiquiti)\b", t):
        return []
    if hay(r"\boled\b", t):
        v, n, suelo, exp = "oled", "Nintendo Switch OLED", 100, True
    elif hay(r"\blite\b", t):
        v, n, suelo, exp = "lite", "Nintendo Switch Lite", 40, True
    elif hay(r"\bv1\b|\bversion 1\b|\bvulnerable\b|\bparcheable\b|\bhac-?001\b(?!\s*\(?-?01)|\b2017\b|\b2018\b|\bprimera (version|generacion)\b|\bxaw\d", t):
        v, n, suelo, exp = "v1", "Nintendo Switch V1", 60, True
    elif hay(r"\bv2\b|\bversion 2\b|\bbateria mejorada\b|\bhac-?001\s*\(?-?01|\bxkw\d", t):
        v, n, suelo, exp = "v2", "Nintendo Switch V2", 60, True
    else:
        # Sin dato no se sabe si es V1 o V2 (la V1 se vende más barata): ficha aparte, que se compara con las demás
        # genéricas y que coherencia mantiene ≤ V1 y ≤ V2. Antes se suponía V2 y salía cara (auditoría 12/11).
        v, n, suelo, exp = "generica", "Nintendo Switch (V1/V2 sin especificar)", 60, False
    return [Candidato(_inicio(m), Producto("consolas", "nintendo", "switch", v, n, "consola", explicito=exp, suelo=suelo))]


def _xbox_series(t: str) -> list[Candidato]:
    m = re.search(r"\b(xbox\s*)?series ([sx])\b", t)
    if not m or not hay(r"\bxbox\b|\bmicrosoft\b", t):
        return []
    if m.group(2) == "s":
        tb = hay(r"\b1tb\b", t)
        v = "1tb" if tb else "512gb"
        return [Candidato(m.start(), Producto("consolas", "microsoft", "xbox-series-s", v,
                                              f"Xbox Series S {'1TB' if tb else '512GB'}", "consola",
                                              explicito=tb or hay(r"\b512gb\b", t), suelo=100))]
    dig = hay(r"\bdigital\b|\bsin lector\b", t)
    v = "digital" if dig else "estandar"
    return [Candidato(m.start(), Producto("consolas", "microsoft", "xbox-series-x", v,
                                          "Xbox Series X Digital" if dig else "Xbox Series X", "consola", suelo=200))]


def _steam_deck(t: str) -> list[Candidato]:
    m = re.search(r"\bsteamdeck\b", t)
    if not m:
        return []
    oled = hay(r"\boled\b", t)
    gb = almacenamiento_gb(t, minimo=64)
    pantalla = "oled" if oled else "lcd"
    v = f"{pantalla}-{_gb_txt(gb)}" if gb else pantalla
    n = f"Steam Deck {pantalla.upper()}{_gb_nombre(gb)}"
    return [Candidato(m.start(), Producto("consolas", "valve", "steam-deck", v, n, "consola",
                                          atributos={"pantalla": pantalla, "almacenamiento_gb": gb},
                                          explicito=gb is not None, suelo=150))]


def _3ds(t: str) -> list[Candidato]:
    m = re.search(r"\b(new )?([23])ds( xl| ll)?\b", t)
    if not m:
        return []
    nuevo, tipo, xl = bool(m.group(1)) or hay(r"\bnew\b", t), m.group(2), bool(m.group(3))
    if tipo == "3":
        v = ("new-xl" if xl else "new") if nuevo else ("xl" if xl else "normal")
        n = "Nintendo " + ("New " if nuevo else "") + "3DS" + (" XL" if xl else "")
    else:
        v = "new-xl" if xl else "normal"
        n = "Nintendo " + ("New 2DS XL" if xl else "2DS")
    return [Candidato(m.start(), Producto("consolas", "nintendo", f"{tipo}ds", v, n, "consola",
                                          suelo=45 if tipo == "3" else 35))]


# "Mando" en los idiomas que salen en Wallapop: comando (pt), controller (en/it), manette (fr), controle (pt-br)...
MANDO = r"(?:mandos?|comandos?|controllers?|controlador(?:es)?|manettes?|joypads?|gamepads?|controles?)"


def _mandos(t: str) -> list[Candidato]:
    """Mandos como producto en sí (no como extra de una consola: eso lo decide la posición)."""
    out = []
    m = re.search(rf"\bdualsense\s*edge\b|\b{MANDO}\b[^.+]{{0,30}}\bedge\b|\bedge\b[^.+]{{0,20}}\b(ps5|dualsense)\b", t)
    if m:
        out.append(Candidato(m.start(), Producto("consolas", "sony", "dualsense-edge", "estandar", "Mando DualSense Edge",
                                                 "mando", suelo=60)))
    else:
        m = re.search(rf"\bdualsense\b|\b{MANDO}\b[^.+]{{0,30}}\bps5\b|\bps5\b[^.+]{{0,6}}\b{MANDO}\b", t)
        if m:
            out.append(Candidato(m.start(), Producto("consolas", "sony", "dualsense", "estandar", "Mando DualSense",
                                                     "mando", suelo=15)))
    m = re.search(rf"\bdualshock4\b|\bdualshock\b[^.+]{{0,20}}\bps4\b|\b{MANDO}\b[^.+]{{0,30}}\bps4\b", t)
    if m:
        out.append(Candidato(m.start(), Producto("consolas", "sony", "dualshock-4", "estandar", "Mando DualShock 4",
                                                 "mando", suelo=8)))
    m = re.search(r"\bjoycon\b", t)
    if m:
        dos = hay(r"\bjoycon\s*2\b|\bswitch2\b", t)
        suelto = (hay(r"\b(izquierdo|derecho|izq|dcho|left|right|l|r)\b|\bsuelto\b|\bun joycon\b|\b1 joycon\b", t)
                  and not hay(r"\bpar\b|\bpareja\b|\bizquierdo y derecho\b|\b2 joycon\b|\bdos joycon\b", t))
        v = "suelto" if suelto else "par"
        n = ("Joy-Con 2" if dos else "Joy-Con") + (" (suelto)" if suelto else " (par)")
        out.append(Candidato(m.start(), Producto("consolas", "nintendo", "joy-con-2" if dos else "joy-con", v, n, "mando",
                                                 explicito=hay(r"\bpar\b|\bpareja\b|\bsuelto|izquierdo|derecho", t),
                                                 suelo=8 if suelto else 15)))
    m = re.search(rf"\bpro\s*controller\b|\b{MANDO}\s+(nintendo\s+)?(switch2?\s+)?pro\b|\b{MANDO}\b[^.+]{{0,30}}\bswitch2?\b[^.+]{{0,15}}\bpro\b", t)
    if m:
        dos = hay(r"\bswitch2\b|\bcontroller 2\b", t)
        out.append(Candidato(m.start(), Producto("consolas", "nintendo", "pro-controller", "switch-2" if dos else "switch",
                                                 "Mando Pro Switch 2" if dos else "Mando Pro Switch", "mando", suelo=15)))
    m = re.search(rf"\b{MANDO}\b[^.+]{{0,30}}\bxbox\b|\bxbox\b[^.+]{{0,25}}\bcontroller\b|\bcontroller\b[^.+]{{0,15}}\bxbox\b|\bxbox elite\b", t)
    if m:
        elite = hay(r"\belite\b", t)
        out.append(Candidato(m.start(), Producto("consolas", "microsoft", "mando-xbox-elite" if elite else "mando-xbox",
                                                 "series-2" if elite else "series",
                                                 "Mando Xbox Elite Series 2" if elite else "Mando Xbox Series",
                                                 "mando", explicito=elite or hay(r"\bseries\b", t), suelo=10)))
    return out


# ───────────────────────── Móviles y tablets ─────────────────────────

_SUELO_IPHONE = {11: 60, 12: 80, 13: 120, 14: 170, 15: 230, 16: 330, 17: 430, 18: 550}


def _iphone(t: str) -> list[Candidato]:
    m = re.search(r"\biphone\s*(1[1-8]|air)\s*(e\b)?\s*(promax|pro|plus|mini|max|\+)?", t)
    if not m:
        m2 = re.search(r"\biphone\b", t)
        if not m2:
            return []
        # "iPhone Apple rosa 13": número suelto en el título
        n2 = re.search(r"(?<![\d/.,])\b(1[1-8])\b(?!\s*(gb|tb|%|/|pulgadas|cm|\.|,\d))", t[m2.end(): m2.end() + 40])
        if not n2:
            return []
        num, e, var = n2.group(1), None, None
        cola = t[m2.end(): m2.end() + 50]
        vm = re.search(r"\b(promax|pro|plus|mini)\b", cola)
        var = vm.group(1) if vm else None
        pos = m2.start()
    else:
        num, e, var, pos = m.group(1), m.group(2), m.group(3), m.start()
        # "iPhone 17 Air" es el iPhone Air (no el 17): el número va delante de "air" (auditoría 12/11)
        if num != "air" and not var and not e and hay(r"^\s*air\b", t[m.end():]):
            num = "air"
    if var == "max" or var is None and hay(r"\bpro\s*max\b", t[pos: pos + 40]):
        var = "promax"
    if var == "+":
        var = "plus"
    nombres = {"promax": "Pro Max", "pro": "Pro", "plus": "Plus", "mini": "Mini"}
    if num == "air":
        modelo, nombre, suelo = "iphone-air", "iPhone Air", 450
    else:
        n = int(num)
        modelo = f"iphone-{n}" + ("e" if e else "") + (f"-{var.replace('promax', 'pro-max')}" if var else "")
        nombre = f"iPhone {n}" + ("e" if e else "") + (f" {nombres[var]}" if var else "")
        suelo = _SUELO_IPHONE.get(n, 60) * (1.3 if var in ("pro", "promax") else 1)
    gb = almacenamiento_gb(t, minimo=64)
    return [Candidato(pos, Producto("moviles", "apple", modelo, _gb_txt(gb), nombre + _gb_nombre(gb), "movil",
                                    atributos={"almacenamiento_gb": gb}, explicito=gb is not None, suelo=suelo))]


def _galaxy_s(t: str) -> list[Candidato]:
    if not hay(r"\bsamsung\b|\bgalaxy\b", t) and not re.match(r"^\W*s\s?2[0-6]\s*(\+|plus|ultra|fe)(\s|$)", t):
        return []
    # "S24 + 2 fundas" no es un S24+: el "+" separado y seguido de otra cosa es "con"
    m = re.search(r"\b(?:galaxy\s*)?s\s?(2[0-6])(\+|\s*(?:plus|ultra|fe|edge)\b|\s+\+(?!\s*(?:\d|[a-z]{3,})))?(?=\b|\s|$|\+)", t)
    if not m:
        return []
    n, var = int(m.group(1)), (m.group(2) or "").strip() or None
    if var == "+":
        var = "plus"
    nombres = {"plus": "+", "ultra": " Ultra", "fe": " FE", "edge": " Edge"}
    modelo = f"galaxy-s{n}" + (f"-{var}" if var else "")
    nombre = f"Samsung Galaxy S{n}" + (nombres[var] if var else "")
    gb = almacenamiento_gb(t, minimo=64)
    suelo = max(40, (n - 19) * 45) * (1.4 if var == "ultra" else 1)
    return [Candidato(m.start(), Producto("moviles", "samsung", modelo, _gb_txt(gb), nombre + _gb_nombre(gb), "movil",
                                          atributos={"almacenamiento_gb": gb}, explicito=gb is not None, suelo=suelo))]


def _pixel(t: str) -> list[Candidato]:
    m = re.search(r"\bpixel\s*(\d{1,2})\s*(a)?\s*(pro\s*xl|pro\s*fold|pro|xl|fold)?\b", t)
    if not m or not (6 <= int(m.group(1)) <= 12):
        return []
    n, a, var = int(m.group(1)), m.group(2), (m.group(3) or "").replace(" ", "")
    modelo = f"pixel-{n}" + ("a" if a else "") + (f"-{var.replace('proxl', 'pro-xl').replace('profold', 'pro-fold')}" if var else "")
    nom_var = {"proxl": " Pro XL", "pro": " Pro", "xl": " XL", "fold": " Fold", "profold": " Pro Fold"}
    nombre = f"Google Pixel {n}" + ("a" if a else "") + nom_var.get(var, "")
    gb = almacenamiento_gb(t, minimo=64)
    return [Candidato(m.start(), Producto("moviles", "google", modelo, _gb_txt(gb), nombre + _gb_nombre(gb), "movil",
                                          atributos={"almacenamiento_gb": gb}, explicito=gb is not None,
                                          suelo=max(40, (n - 5) * 45)))]


def _ipad(t: str) -> list[Candidato]:
    m = re.search(r"\bipad\b\s*(pro|air|mini)?", t)
    if not m:
        return []
    tipo = m.group(1) or "base"
    cola = t[m.end(): m.end() + 60]
    gen = None
    g = re.search(r"\b(\d{1,2})\s*(a|o|\.a|\.)?\s*(generacion|gen|generation)\b", t)
    if g:
        gen = g.group(1)
    chip = re.search(r"\b(m[1-5])\b", t)
    tam = None
    tm = re.search(r"\b(9[.,]7|10[.,]5|10[.,]9|12[.,]9|11|13)\s*(\"|''|pulgadas|pulg|inch|in)?", cola)
    num_tras = re.match(r"\s*(\d{1,2})\b(?!\s*(gb|tb|%|/|a\b|o\b|\.a))", cola)
    if tipo == "base":
        if gen is None and hay(r"\ba16\b", t):
            gen = "11"
        if gen is None and num_tras and 1 <= int(num_tras.group(1)) <= 11:
            gen = num_tras.group(1)
    elif tipo == "air":
        if chip:
            gen = chip.group(1)
        elif gen is None and num_tras and 1 <= int(num_tras.group(1)) <= 5:
            gen = num_tras.group(1)
        if tm and tm.group(1) in ("11", "13"):
            tam = tm.group(1)
    elif tipo == "mini":
        if chip is None and gen is None and num_tras and 1 <= int(num_tras.group(1)) <= 7:
            gen = num_tras.group(1)
        if hay(r"\ba17\b", t):
            gen = "a17"
    else:  # pro
        if chip:
            gen = chip.group(1)
        if tm:
            tam = tm.group(1).replace(",", ".")
    modelo = "ipad" + ("" if tipo == "base" else f"-{tipo}") + (f"-{gen}" if gen else "") + \
             (f"-{tam.replace('.', '-')}" if tam else "")
    nom_tipo = {"base": "iPad", "pro": "iPad Pro", "air": "iPad Air", "mini": "iPad mini"}[tipo]
    if gen:
        nom_gen = f" {gen.upper()}" if gen.startswith(("m", "a")) else (f" {gen}.ª gen" if tipo == "base" else f" {gen}")
    else:
        nom_gen = ""
    nombre = nom_tipo + nom_gen + (f" {tam}\"" if tam else "")
    gb = almacenamiento_gb(t, minimo=16)
    return [Candidato(m.start(), Producto("moviles", "apple", modelo, _gb_txt(gb), nombre + _gb_nombre(gb), "tablet",
                                          atributos={"tipo": tipo, "generacion": gen, "pulgadas": tam,
                                                     "almacenamiento_gb": gb,
                                                     "celular": hay(r"\bcellular|\b4g\b|\b5g\b|\blte\b|\bsim\b", t)},
                                          explicito=gb is not None and (gen is not None or tipo == "pro" and tam is not None),
                                          suelo=40))]


# ───────────────────────── Lego ─────────────────────────

TEMAS_LEGO = [
    ("star wars", "Star Wars"), ("technic", "Technic"), ("harry potter", "Harry Potter"), ("city", "City"),
    ("creator expert", "Creator Expert"), ("creator", "Creator"), ("ninjago", "Ninjago"), ("friends", "Friends"),
    ("marvel", "Marvel"), ("super heroes", "Super Heroes"), ("batman", "DC"), (r"\bdc\b", "DC"), ("duplo", "Duplo"),
    ("architecture", "Architecture"), ("speed champions", "Speed Champions"), ("minecraft", "Minecraft"),
    ("disney", "Disney"), ("botanical", "Botanicals"), ("icons", "Icons"), ("ideas", "Ideas"), ("classic", "Classic"),
    ("super mario", "Super Mario"), ("jurassic", "Jurassic World"), ("castle", "Castle"), ("pirat", "Piratas"),
    ("seÑor de los anillos|senor de los anillos|lord of the rings", "El Señor de los Anillos"),
    ("indiana jones", "Indiana Jones"), ("avatar", "Avatar"), ("fortnite", "Fortnite"), ("one piece", "One Piece"),
    ("stranger things", "Stranger Things"), ("dreamzzz", "DREAMZzz"), ("monkie kid", "Monkie Kid"),
    ("bionicle", "Bionicle"), ("elves", "Elves"), ("chima", "Chima"), ("art\\b", "Art"), ("dots", "DOTS"),
    ("brickheadz", "BrickHeadz"), ("animal crossing", "Animal Crossing"), ("wednesday|miercoles", "Wednesday"),
    ("pokemon", "Pokémon"), ("f1|formula 1", "F1"),
]

_CTX_NUM = r"\b(lego|set|ref|referencia|n|no|num|numero|modelo|#|codigo)\.?\s*:?\s*$"


def numeros_lego(t: str, es_titulo: bool) -> list[str]:
    """Números de set (4-6 cifras) del texto, descartando años, piezas, precios, medidas..."""
    out = []
    for m in re.finditer(r"(?<![\d.,/x-])(\d{4,6})(?![\d%€/]|[.,]\d|x\d|\s*(piezas|pzs|pcs|pz|pieces|eur|euros|cm|mm|gb|años|anos|ml|g\b|kg|"
                         r"pegatinas|stickers|minifig\w*|figuras|cartas|uds|unidades))", t):
        num = m.group(1)
        antes = t[max(0, m.start() - 14): m.start()]
        pegado = re.search(r"([a-z]+)$", t[:m.start()])
        if pegado and pegado.group(1) not in ("lego", "ref", "n", "no", "set", "nr", "num"):
            continue                    # código de minifigura (sh0397, sw0001, col123…), no un set
        if not es_titulo and len(num) == 6:
            continue                    # en la descripción, 6 cifras suelen ser códigos de artículo/EAN
        if 1990 <= int(num) <= 2030 and not re.search(_CTX_NUM, antes):
            continue                    # año
        if not es_titulo and re.search(r"(tel|telefono|movil|cp|codigo postal|whatsapp)\D{0,6}$", antes):
            continue
        if num not in out:
            out.append(num)
    return out


def tema_lego(t: str) -> str | None:
    for pat, nom in TEMAS_LEGO:
        if re.search(pat, t):
            return nom
    return None


def lego(titulo: str, desc: str) -> tuple[Producto | None, dict]:
    """Devuelve (producto, info). info: {"numeros_titulo":[..], "numeros_desc":[..], "origen":..}."""
    nt = numeros_lego(titulo, True)
    nd = numeros_lego(desc[:1500], False) if desc else []
    info = {"numeros_titulo": nt, "numeros_desc": nd}
    tema = tema_lego(titulo) or tema_lego(desc[:400] if desc else "")
    num = None
    if len(nt) == 1:
        num, info["origen"] = nt[0], "titulo"
    elif len(nt) > 1:
        info["origen"] = "varios_titulo"
    elif len(nd) == 1:
        num, info["origen"] = nd[0], "descripcion"
    elif len(nd) > 1:
        info["origen"] = "varios_descripcion"
    if not num:
        return None, info
    nombre = f"LEGO {tema + ' ' if tema else ''}{num}"
    return Producto("lego", "lego", num, None, nombre, "lego", atributos={"tema": tema}, explicito=True), info


# ───────────────────────── Registro ─────────────────────────

DETECTORES = [_mandos, _ps5, _ps4, _switch, _xbox_series, _steam_deck, _3ds, _iphone, _galaxy_s, _pixel, _ipad]

# Productos reales que no están en el catálogo (no son "no_es_producto": son otra cosa vendible).
FUERA_CATALOGO = re.compile(
    r"\b(xbox one|xbox 360|ps3|ps2|psp|ps vita|psvita|wii u|wii|game ?boy|gameboy|nintendo ds|\bds lite|"
    r"playstation portal|ps portal|portal ps5|ps5 portal|remote player|playstation vr2?|ps ?vr2?|rog ally|xbox ally|legion go|msi claw|meta quest|oculus|psvr|playstation portal|"
    r"iphone (x|xr|xs|se|[4-9])|galaxy (a|z|note|tab|m)\s?\d*\w*|galaxy s\s?([2-9]|1\d|iii|ii)\b\+?|samsung (fold|flip|s[2-9]\b|s1\d)\w*|iphone duo|xiaomi|redmi|poco|huawei|oppo|realme|motorola|"
    r"oneplus|honor|nothing phone|apple watch|airpods|sega|megadrive|snes|nes|n64|gamecube)\b")
