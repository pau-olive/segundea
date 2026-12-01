"""anuncio → ficha + grado + extras + problemas + arreglable (por reglas; IA opcional para dudosos)."""
import json
import logging
import re
import time

from . import catalogo, estado
from .texto import hay, limpiar

log = logging.getLogger("segundea.normalizar")

VERSION = 7            # súbela al cambiar reglas: re-normaliza lo hecho por reglas con versión menor
UMBRAL_DUDOSO = 0.55   # por debajo, si la IA está activa, se le pregunta

# Taxonomías de Wallapop que casi nunca son el producto
TAX_JUEGO = {"Video games", "Video game merchandising", "Video game manuals & guides", "PC games"}
TAX_PRODUCTO = {"Consoles", "Smartphones", "Tablets", "Other phones", "Gaming laptops"}
TAX_ACCESORIO = {"Cell phone cases and covers", "Tempered glass for cell phones", "Cell phone chargers and cables",
                 "Cell phone batteries", "Tablet accessories", "Other cell phone and smartwatch accessories"}
# Periféricos: si Wallapop lo clasifica aquí, una consola/móvil solo es creíble si el título dice "consola"
TAX_PERIFERICO = {"Gaming headsets", "Headphones", "PC steering wheels", "Keyboards", "Mice", "Gaming mice",
                  "PC controllers", "Virtual reality headsets", "Remote controls", "PC gaming accessories",
                  "Other computer accessories", "Computer cables", "Laptop accessories", "Handsfree",
                  "Other audio devices", "Powerbanks"}
TAX_ACCESORIO_CONSOLA = "Accessories & spare parts for consoles"

# Sustantivos que, delante del producto en el título, lo convierten en accesorio/pieza/otra cosa
_NO_PRODUCTO_DELANTE = re.compile(
    r"\b(fundas?|carcasas?|protector\w*|cristal(es)?|templados?|cargador\w*|cables?|soportes?|bases?|dock|estuches?|"
    r"bolsas?|maletin|caja|cajas|skins?|vinilos?|pegatinas?|adaptador\w*|auriculares|cascos|volantes?|teclados?|raton|"
    r"pencil|lapiz|correas?|juegos?|videojuegos?|game|tarjetas?|micro ?sd|sd|memoria|discos?|ssd|hdd|kit|grips?|"
    r"gatillos?|thumbs?|palancas?|joysticks?|sticks?|botones|boton|ventilador\w*|fuente|alimentador|transformador|"
    r"mochila|manual(es)?|guia|poster|figuras?|amiibos?|camaras?|lentes?|cubre\w*|tapas?|reparacion\w*|reparamos|"
    r"servicio|mantenimiento|limpieza|pasta( termica)?|piezas?|repuestos?|recambios?|placas?|pantallas?|baterias?|display|lcd|flex|conector\w*|"
    r"puertos?|altavoz|marco|chasis|hdmi|torre|estacion|organizador|expositor|vitrina|lampara|llavero|camiseta|"
    r"taza|mesa|silla|cartucho|tapete|cuadro|libro|revista|cartas|peluche|reloj|smartwatch|watch|airpods|"
    r"modchip|chip|joystick|pulsera|cargadores|antena|cubierta|film|parches?|silicona|pie|stand|mandos?|controlador\w*|"
    r"accesorios?|mejoras?|modificacion\w*|sustitucion|cambio de|actualizacion|auricular|headsets?|"
    # italiano / portugués / inglés / francés (aparecen bastante en Wallapop)
    r"batteria|batterie|schermo|cover|custodia|caricatore|cavo|pellicola|vetro|scocca|capa|capinha|pelicula|"
    r"carregador|cabo|ecra|suporte|comandos?|bateria nueva|battery|screen|case|charger|controllers?|joypads?|gamepads?|"
    r"manettes?|controles?|cuffie|auricolari|auscultadores|headphones?|earphones|casque|volante|tastiera|keyboard|"
    r"estojo|protetor|piedini|ricambi?|chargeur|housse|etui|coque|supporto|giochi|gioco|jogos?|jeux?|visore|"
    r"\d{2,3} ?w|"
    # marcas de periféricos que llevan el nombre de la consola/móvil: "Astro A50 X PS5", "Logitech Combo Touch iPad"
    r"astro|hyperx|steelseries|razer|turtle beach|logitech|corsair|kraken|pdp|nacon|thrustmaster|hori|"
    r"pulse (3d|elite|explore)|inzone|airlite|"
    # 13/11: «Magic Switch v2 con adaptador y micro sd» (dongle/adaptador, no la consola)
    r"magic|mayflash|dongle|rcm|jig|inyector|payload)\b")
# Accesorio justo DETRÁS del producto, sin "con/+/y" entre medias: "PS5 auriculares", "iPhone 15 Pro funda MagSafe"
_ACCESORIO_DETRAS = re.compile(
    r"\b(auriculares?|auricolari|cuffie|auscultadores|headsets?|headphones?|cascos|casque|fundas?|custodia|capa|"
    r"capinha|estojo|estuche|housse|etui|coque|cover|case|cargador\w*|carregador|caricatore|chargeur|charger|"
    r"base de carga|estacion de carga|soportes?|supporto|suporte|volantes?|protector\w*|cristal templado|visore)\b"
    r"(?!\s*(\w+\s+)?(incluid\w*|de regalo|regalo|gratis|inclus\w*|included|incluso|original(es)? incluid\w*))")
_CONECTOR = re.compile(r"\b(con|y|e|mas|incluye|incluido|with|and|com|avec|et|plus|regalo|o|ou|oppure|or)\b|[+,/&]|"
                       r"\b\d+ ?(gb|tb)\b")
# Fabricantes de mandos/periféricos de terceros: "SCUF Omega Controller PS5" no es un DualSense
_MARCAS_TERCEROS = r"\b(scuf|nacon|pdp|hori|powera|8bitdo|gamesir|razer|thrustmaster|bigben|ipega|mars gaming|" \
                   r"turtle beach|victrix|steelseries|logitech|hyperx|astro|trust|krom|newskill|ardistel|indeca)\b"
_PRODUCTO_PALABRA = re.compile(r"\b(consola|console|movil|telefono|smartphone|telemovel|cellulare|tablet)\b")
# Accesorio o recambio en cualquier parte del título (se usa junto al precio): "iPhone 13 batería original" a 30 €
_PIEZA_SUELTA = re.compile(
    r"\b(baterias?|batteria|battery|pantallas?|schermo|display|lcd|carcasas?|scocca|tapas?( trasera)?|cargador\w*|"
    r"caricatore|cables?|cavo|fundas?|custodia|cover|capa|protector\w*|cristal templado|pelicula|soportes?|"
    r"base de carga|estacion de carga|dock|mandos?|controller|joycons?|juegos?|videojuegos?|giochi|pack|lote|"
    r"estuche|caja|box|kit|piezas?|repuestos?|recambios?|placa( base)?|chasis|accesori\w*)\b"
    r"(?!\s*(\d+ ?%|al \d|del \d|rot\w*|rajad\w*|agrietad\w*|partid\w*|danad\w*|cambiad\w*|nueva al|original al|"
    r"incluid\w*|original(es)? incluid\w*))")
# La descripción empieza describiendo otra cosa: "Dos videojuegos para Xbox...", "Mando con cable para Switch..."
_DESC_OTRA_COSA = re.compile(
    r"^\W*((\w+\W+){0,2}?)(videojuegos?|juegos?|giochi|videogioco|mandos?|funda|custodia|carcasa|baterias?|batteria|"
    r"pantalla|cargador|cable|soporte|base de carga|estacion de carga|estuche|protector|cristal templado|tapa|"
    r"caja (original )?vacia|pegatinas?|skin|figura|amiibo|tarjeta|pack de (juegos|fundas)|"
    r"componentes|piezas|repuesto|auriculares?|cascos|headsets?|cuffie|auricolari|auscultadores|casque|comandos?|"
    r"manettes?|controllers?|volantes?)\b")
_REFERENCIA_DELANTE = re.compile(r"\b(para|por|compatib\w*|compativ\w*|con|de|del|tipo|estilo|como|similar|igual|per|pour|for)"
                                 r"\s*(el |la |los |las |un |una |mi |il |o |a |le |the )?$")
_INTENCION = re.compile(r"\b(busco|compro|se busca|intercambio|cambiaria|permuto|alquilo|alquiler)\b|^\W*cambio\b|\bcambio\W*$|\bcambio por\b|\bo cambio\b|\bcambio o\b|"
                        r"^\W*(scambio|troco|troca)\b|\b(scambio|troco|troca)\W*$|\b(scambio|troco|troca) (con|per|por)\b|\b(o|ou) (scambio|troco|troca)\b")
# Intención en la DESCRIPCIÓN: "SOLO ME INTERESA CAMBIO por portátil" (la del título no lo decía; auditoría 12/11)
_INTENCION_DESC = re.compile(
    r"\bsolo\s+(me\s+interesan?\s+|busco\s+|quiero\s+|acepto\s+)?(el\s+|un\s+)?(cambio|intercambio|permuta|trueque)s?\b"
    r"(?!\s+(de|en|a|con)\s)|"
    r"\bunicamente\s+(cambio|intercambio|permuta)\b|\bno\s+(lo\s+|la\s+)?vendo\b[^.\n]{0,25}\b(cambio|intercambio|permuto)\b|"
    r"\bno\s+esta\s+a\s+la\s+venta\b|^\W*(cambio|intercambio|permuto)\b(?!\s+de\s+(pantalla|bateria|pasta))")
# Servicio (reparación, limpieza...) anunciado con el nombre de la consola: "Limpieza y pasta térmica PS4" 30 € de mano de obra
_SERVICIO_TIT = re.compile(r"^\W*(limpieza|mantenimiento|reparacion\w*|reparamos|reparo|arreglo|arreglamos|sustitucion|instalacion|"
                           r"desbloqueo|liberacion|flasheo|servicio|cambio de (pantalla|bateria|pasta|joystick|ventilador))\b")
_SERVICIO_DESC = re.compile(r"\bmano de obra\b|\bpresupuesto (cerrado|sin compromiso|aparte|previo)\b|\bse presupuesta\b|"
                            r"\bte (la |lo )?(reparamos|arreglamos|limpiamos|cambiamos)\b|\breparamos\b|"
                            r"\bservicio (tecnico )?de (reparacion|limpieza|sustitucion|mantenimiento|desbloqueo)\b|"
                            r"\bgarantia de \d+ (meses|dias) en la reparacion\b|\btrae(nos)? tu (consola|movil|telefono)\b")
_MARCA = {"redmi": "xiaomi", "poco": "xiaomi", "galaxy": "samsung", "iphone": "apple", "apple": "apple",
          "ps3": "sony", "ps2": "sony", "psp": "sony", "ps": "sony", "psvita": "sony", "playstation": "sony",
          "wii": "nintendo", "nintendo": "nintendo", "game": "nintendo", "gameboy": "nintendo", "ds": "nintendo",
          "xbox": "microsoft", "snes": "nintendo", "nes": "nintendo", "n64": "nintendo", "gamecube": "nintendo"}
_CONSOLA_PALABRA = re.compile(r"\b(consola|pack|bundle|edicion|lote)\b")


PAIS_PERMITIDO = "ES"     # solo se compra en España: Wallapop también enseña anuncios de Portugal, Italia y Andorra


def fuera_de_espana(pais: str | None, cp: str | None = None) -> bool:
    """¿El anuncio es de fuera de España? `pais` = country_code de Wallapop (raw.location). Sin país,
    un código postal portugués ("4405-956") también lo delata. Sin datos se supone España."""
    if pais:
        return pais.strip().upper() != PAIS_PERMITIDO
    return bool(cp and re.fullmatch(r"\s*\d{4}-\d{3}\s*", cp))


def _vacio(conf: float, motivo: str, problemas: list | None = None) -> dict:
    return {"ficha_id": None, "clave": None, "nombre": None, "nicho": None, "grado": None, "extras": {},
            "problemas": problemas or [], "conf": round(conf, 2), "motivo": motivo}


def _familias(cands: list) -> set[str]:
    return {c.producto.modelo.split("-")[0] for c in cands if c.producto.familia in ("consola", "movil", "tablet")}


def _principal(t: str, cands: list) -> tuple[catalogo.Candidato | None, str]:
    """El primer candidato del título que no sea una referencia ('funda PARA iphone 15')."""
    for c in sorted(cands, key=lambda c: c.pos):
        antes = t[max(0, c.pos - 22): c.pos]
        if _REFERENCIA_DELANTE.search(antes) and not re.search(rf"\bconsola\s+(de\s+)?$|\b{catalogo.MANDO}\s+(de\s+)?$", antes) \
                and not (c.producto.familia == "mando" and re.search(r"\b(par|pareja|juego) de\s*$", antes)):
            continue
        return c, ""
    return None, "solo_referencias"


def _detectar(t: str) -> list:
    out = []
    for d in catalogo.DETECTORES:
        out.extend(d(t))
    # quitar menciones de consola que forman parte de un mando ("mando ps5" → no es la PS5)
    mandos = [c for c in out if c.producto.familia == "mando"]
    if mandos:
        def tapada(c):
            for m in mandos:
                if m.pos < c.pos <= m.pos + 40:
                    return True                              # "mando ps5"
                if c.pos < m.pos <= c.pos + 15 and not re.search(r"\+|\by\b|\bcon\b|,|\bmas\b", t[c.pos:m.pos]):
                    return True                              # "ps4 dualshock 4"
            return False
        out = [c for c in out if c.producto.familia == "mando" or not tapada(c)]
    return out


def identificar(texto: str, nicho: str | None = None, *, titulo: str | None = None, condicion: str | None = None,
                taxonomia: list | None = None, precio: float | None = None, garantia: bool | None = None,
                crear_ficha: bool = True, arreglos: list | None = None, pais: str | None = None,
                cp: str | None = None, modelo_wallapop: str | None = None) -> dict:
    """Identifica producto, grado, extras y problemas.
    `texto`: título + descripción (o lo que escriba Pau al tasar). Si no se pasa `titulo`, la 1.ª línea es el título.
    `pais`/`cp`: ubicación del anuncio; si es de fuera de España se añade el problema `fuera_de_espana`.
    `modelo_wallapop`: texto de «características» del detalle (modelo que elige el vendedor), para la variante.
    Devuelve el dict del contrato (+ "arreglable", "motivo", "grado_origen" y "producto" internos)."""
    if titulo is None:
        partes = (texto or "").split("\n", 1)
        titulo, desc = partes[0], (partes[1] if len(partes) > 1 else "")
    else:
        desc = texto or ""
        if desc.startswith(titulo):
            desc = desc[len(titulo):]
    tt, td = limpiar(titulo), limpiar(desc)
    todo = (tt + "\n" + td).strip()
    tax = (taxonomia or [None])[-1] if taxonomia else None
    r = _identificar_producto(tt, td, nicho, tax, precio, limpiar(modelo_wallapop) if modelo_wallapop else None)
    prod = r.pop("producto", None)
    fam = prod.familia if prod else None
    es_nuevo = estado.buscar_afirmado(estado.NUEVO_FUERTE, todo, 9) is not None
    probs = r["problemas"] + [p for p in estado.problemas(todo, es_nuevo) if p not in r["problemas"]]
    if fuera_de_espana(pais, cp) and "fuera_de_espana" not in probs:
        probs.append("fuera_de_espana")
    r["problemas"] = probs
    if prod:
        g, origen = estado.grado(todo, condicion)
        if "pantalla_rota" in probs or "para_piezas" in probs or "no_enciende" in probs:
            g, origen = "D", "problemas"
        r["grado"], r["grado_origen"] = g, origen
        if origen == "supuesto":
            r["conf"] = round(r["conf"] - 0.05, 2)
        r["extras"] = estado.extras(tt, todo, fam, garantia)
        gb = prod.atributos.get("almacenamiento_gb")
        if gb:
            r["extras"]["almacenamiento_gb"] = gb
        if prod.familia == "mando":
            n = re.search(r"^\W*(\d|dos|tres|cuatro|par de|pareja de)\s", tt)
            if n and prod.modelo not in ("joy-con", "joy-con-2"):
                r["extras"]["unidades"] = {"dos": 2, "tres": 3, "cuatro": 4, "par de": 2, "pareja de": 2}.get(n.group(1)) or int(n.group(1))
        # Switch sin Joy-Con: no es avería, pero el precio de mercado es el de la consola completa (auditoría 12/11:
        # "necesita unos mandos ... es solo comprarle mandos y jugar")
        if prod.modelo in ("switch", "switch-2") and prod.variante != "lite" and prod.familia == "consola" and \
                (r["extras"].get("mandos") == 0 or estado.buscar_afirmado(_FALTAN_MANDOS, todo, 9)):
            r["extras"]["mandos"] = 0
            if "incompleto" not in r["problemas"]:
                r["problemas"].append("incompleto")
        # el título dice un modelo y la descripción otro de la misma familia (Pixel 8a / "Google Pixel 7a")
        otro = modelo_en_descripcion(prod, td, r.get("motivo")) or \
            modelo_en_wallapop(prod, limpiar(modelo_wallapop) if modelo_wallapop else None)
        # PS5 «a secas» (13/11: «Sony PlayStation 5 (PS5)» + «Acabado en blanco y negro»): nadie dice si tiene lector y
        # la ficha supone «con lector»; la Digital vale 50-80 € menos ⇒ el precio de venta no es seguro
        if not otro and prod.modelo == "ps5" and prod.variante == "estandar" and not catalogo.ps5_con_lector_dicho(
                tt, td, limpiar(modelo_wallapop) if modelo_wallapop else None):
            otro = "PS5 sin decir si tiene lector"
        if otro:
            r["problemas"].append("modelo_dudoso")
            r["conf"] = round(min(r["conf"], 0.5), 2)
            r["motivo"] = f"{r.get('motivo')}|modelo_dudoso({otro})"
        if crear_ficha:
            r["ficha_id"] = ficha_id(prod)
        r["producto"] = prod
    else:
        r["grado"], r["grado_origen"] = None, None
    if arreglos is None:
        arreglos = cargar_arreglos()
    r["arreglable"] = estado.arreglos_aplicables(todo, r.get("nicho") or nicho, arreglos) if prod else []
    return r


_FALTAN_MANDOS = re.compile(
    r"\b(sin|faltan?|le faltan?|no (incluye|lleva|tiene|trae|viene con)|necesita|comprarle|hay que comprar(le)?|"
    r"tendras que comprar(le)?|solo (hay que )?comprar(le)?)\s+(\w+\s+)?(los |unos |sus |el |un |dos |2 )?(joycon|mandos?)\b|"
    r"\bsolo (la )?(consola|pantalla|tablet)\b(?! (y|con|\+|mas))")
# Familias de móvil donde la descripción puede delatar otro modelo
_LINEAS_MOVIL = ("iphone", "pixel", "galaxy")      # iPad no: la descripción suele ser más o menos concreta, no otra
# delante de la mención en la descripción: es una referencia, no el producto ("funda para iPhone 15", "vengo del 13")
_REF_DESC = re.compile(r"\b(para|compatib\w*|como|que el|que la|vs|versus|antes|anterior|vengo|venia|tenia|tengo|compre|comprado|"
                       r"cambio|cambiado|cambiaria|permuto|paso|pasado|actualizo|actualizado|mejor|igual|perfil|tambien|otro|otra|"
                       r"del|al|el nuevo|por el|por un|por una|en lugar|en vez) +(\w+ +)?$")   # sin saltar de línea: «solo para hoy\niPhone 13 mini»


def modelo_en_descripcion(prod, td: str, motivo: str | None) -> str | None:
    """Nombre del otro modelo si la descripción (lo primero que dice) habla claramente de otro modelo de la
    misma línea que el título (título «Pixel 8a», descripción «Móvil Google Pixel 7a…»). Solo móviles/tablets."""
    if not td or prod.familia not in ("movil", "tablet") or not (motivo or "").startswith("reglas:titulo"):
        return None
    linea = prod.modelo.split("-")[0]
    if not linea.startswith(_LINEAS_MOVIL):
        return None
    for c in sorted(_detectar(td[:600]), key=lambda c: c.pos):
        q = c.producto
        if q.familia != prod.familia or not q.modelo.startswith(_LINEAS_MOVIL) or q.modelo.split("-")[0][:4] != linea[:4]:
            continue
        if _REF_DESC.search(td[max(0, c.pos - 25):c.pos]) or _REFERENCIA_DELANTE.search(td[max(0, c.pos - 22):c.pos]):
            continue
        if q.modelo.startswith("iphone") and not re.match(r"iphone\s*(1\d|air)\b", td[c.pos:c.pos + 12]):
            continue                    # "iphone o android ... 12 meses": número suelto lejos, no es una mención
        return q.nombre if q.modelo != prod.modelo else None    # la primera mención de la línea manda
    return None


def modelo_en_wallapop(prod, modelo_wallapop: str | None) -> str | None:
    """Nombre del modelo que eligió el vendedor en las «características» de Wallapop si es OTRO de la misma línea
    (13/11: título «iPhone 13 SOLO HOY», características «iPhone 13 mini · 128 GB», descripción «iPhone 13 mini»)."""
    if not modelo_wallapop or prod.familia not in ("movil", "tablet"):
        return None
    linea = prod.modelo.split("-")[0]
    if not linea.startswith(_LINEAS_MOVIL):
        return None
    for c in _detectar(modelo_wallapop):
        q = c.producto
        if q.familia == prod.familia and q.modelo.split("-")[0][:4] == linea[:4]:
            return q.nombre if q.modelo != prod.modelo else None
    return None


def _identificar_producto(tt: str, td: str, nicho: str | None, tax: str | None, precio: float | None,
                          modelo_wallapop: str | None = None) -> dict:
    # 1) intención: busco / compro / cambio (en el título)
    if _INTENCION.search(tt) and not re.search(r"\b(cambio de (pantalla|bateria|pasta|carcasa|joystick)|recambio)\b", tt):
        return _vacio(0.85, "intencion", ["no_es_producto"])
    if _INTENCION_DESC.search(td[:1500]):
        return _vacio(0.8, "intencion_descripcion", ["no_es_producto"])
    if _SERVICIO_TIT.search(tt) or _SERVICIO_DESC.search(td[:1500]):
        return _vacio(0.85, "servicio", ["no_es_producto"])
    # 2) Lego
    if hay(r"\blego\b", tt) or (nicho == "lego" and hay(r"\blego\b", td[:300])):
        return _lego(tt, td, tax)
    # 3) consolas / mandos / móviles
    cands = _detectar(tt)
    origen = "titulo"
    if not cands:
        if tax in TAX_JUEGO or tax in TAX_ACCESORIO:
            return _vacio(0.75, "no_es_producto_taxonomia", ["no_es_producto"])
        fuera = catalogo.FUERA_CATALOGO.search(tt)
        marcas = {_MARCA.get(f.group(0).split()[0], f.group(0).split()[0]) for f in catalogo.FUERA_CATALOGO.finditer(tt)}
        if fuera and len(marcas) >= 2 and hay(r"\by\b|\+|,", tt):
            return _vacio(0.75, "lote_mezclado", ["no_es_producto"])
        if fuera:
            m = _NO_PRODUCTO_DELANTE.search(tt)
            if m and (m.start() < fuera.start() or m.group(0) in ("juegos", "videojuegos")):
                return _vacio(0.8, f"accesorio:{m.group(0)}", ["no_es_producto"])
            return _vacio(0.75, f"fuera_catalogo:{fuera.group(0)}")
        if tax and tax not in TAX_PRODUCTO and tax not in ("Toys", "Others", "Other", "Consoles & accessories"):
            return _vacio(0.7, f"otra_categoria:{tax}", ["no_es_producto"])
        if re.match(r"^\W*(\w+\W+){0,1}?" + _NO_PRODUCTO_DELANTE.pattern, tt):
            return _vacio(0.65, "otra_cosa", ["no_es_producto"])
        # título pobre ("‼️ OFERTA ‼️"): probar con el principio de la descripción
        cands = [c for c in _detectar(td[:160]) if c.pos < 120]
        origen = "descripcion"
        if not cands:
            return _vacio(0.3, "sin_producto")
        texto_ref = td
    else:
        texto_ref = tt
    c, motivo = _principal(texto_ref, cands)
    if c is None:
        return _vacio(0.8, motivo, ["no_es_producto"])
    p = c.producto
    antes = texto_ref[:c.pos]
    fuera = catalogo.FUERA_CATALOGO.search(texto_ref)
    if fuera and fuera.start() <= c.pos + 10 and origen == "titulo" and not fuera.group(0).startswith("ipad") \
            and not _REFERENCIA_DELANTE.search(texto_ref[max(0, fuera.start() - 22): fuera.start()]):
        return _vacio(0.7, f"fuera_catalogo:{fuera.group(0)}")
    # 4) ¿qué va delante? "Funda iPhone 15", "Juego PS5", "Pantalla iPhone 14"
    m = _NO_PRODUCTO_DELANTE.search(antes)
    if m and not (p.familia == "mando" and re.match(rf"(sticks?|joysticks?|{catalogo.MANDO})$", m.group(0))) \
            and not _CONSOLA_PALABRA.search(antes[: m.start()] + " "):
        if not (tax in TAX_PRODUCTO and precio is not None and p.suelo and precio >= p.suelo * 1.2
                and m.group(0) in ("maletin", "estuche", "funda", "fundas", "caja", "pack", "kit")):
            return _vacio(0.85, f"accesorio:{m.group(0)}", ["no_es_producto"])
        conf_extra = -0.3                               # "¡Maletín! Nintendo Switch con accesorios" 140 €
    else:
        conf_extra = 0.0
    # 4b) accesorio justo detrás: "PS5 auriculares inalámbricos", "iPhone 15 Pro funda MagSafe"
    if origen == "titulo" and p.familia in ("consola", "movil", "tablet") and not _PRODUCTO_PALABRA.search(tt):
        for d in _ACCESORIO_DETRAS.finditer(tt, c.pos):
            entre = tt[c.pos:d.start()]
            if len(entre.split()) <= 5 and not _CONECTOR.search(entre) and \
                    not re.search(r"\b(\d+|dos|tres|un|una|unos|unas|su|sus)\s+$", entre):
                return _vacio(0.8, f"accesorio:{d.group(1)}", ["no_es_producto"])
            break
    # 4c) taxonomía de periférico/accesorio de consola: solo es la consola si el título lo deja claro
    if p.familia in ("consola", "movil", "tablet") and not _PRODUCTO_PALABRA.search(tt):
        if tax in TAX_PERIFERICO:
            return _vacio(0.8, f"taxonomia:{tax}", ["no_es_producto"])
        if tax == TAX_ACCESORIO_CONSOLA and p.familia == "consola" and \
                (precio is None or not p.suelo or precio < p.suelo * 1.5) and not _CONSOLA_PALABRA.search(tt):
            return _vacio(0.75, f"taxonomia:{tax}", ["no_es_producto"])
    # clones / compatibles
    if p.familia == "mando" and (
            hay(r"\bcompatib\w*|\bcompativ\w*|\b(no|non|nao|not) original\w*\b|\bgeneric\w*\b|\breplica\b|\bimitacion\b|"
                r"\btipo\b|\bclon\w*\b|" + _MARCAS_TERCEROS, tt) or
            hay(r"\b(joycon|mandos?|controlador\w*|dualsense|pro controller)\s+(\w+\s+)?compatibles?\b|\bno (es |son )?original\w*\b|"
                r"\bgeneric[oa]s?\b|\bclon(es|ico)?\b|\bmarca blanca\b|\bde otra marca\b", td[:300])):
        return _vacio(0.8, "mando_compatible", ["no_es_producto"])
    if hay(r"\bpiezas\b|\brepuestos?\b|\bplaca base\b|\bdespiece\b", tt) and not hay(r"\bpara (piezas|despiece|reparar)\b", tt):
        return _vacio(0.8, "piezas", ["no_es_producto"])
    if hay(r"\bcaja vacia\b|\bsolo (la )?caja\b|\bsolo caja\b|\bunicamente (la )?caja\b", tt + " " + td[:200]):
        return _vacio(0.85, "caja_vacia", ["no_es_producto"])
    # 5) lotes mezclados: dos consolas/móviles distintos unidos
    fams = _familias([x for x in cands if x.pos >= 0])
    if len(fams) >= 2 and hay(r"\by\b|\+|,|/|\blote\b|\bpack\b", tt) and p.familia in ("consola", "movil", "tablet"):
        otras = [x for x in cands if x is not c and x.producto.familia == p.familia and x.producto.modelo.split("-")[0] != p.modelo.split("-")[0]]
        if otras and not _REFERENCIA_DELANTE.search(texto_ref[max(0, otras[0].pos - 22): otras[0].pos]):
            return _vacio(0.7, "lote_mezclado", ["no_es_producto"])
    if hay(r"\blote\b", tt) and hay(r"\b(juegos|videojuegos)\b", tt) and p.familia != "consola":
        return _vacio(0.8, "lote_juegos", ["no_es_producto"])
    # almacenamiento solo en la descripción: "iPhone 15 Pro" + "de 128 GB en perfecto estado"
    if p.familia in ("movil", "tablet") and p.variante is None and td:
        gb = catalogo.almacenamiento_gb(td[:300], minimo=16 if p.familia == "tablet" else 64)
        if gb:
            p.variante, p.explicito = catalogo._gb_txt(gb), True
            p.nombre += catalogo._gb_nombre(gb)
            p.atributos["almacenamiento_gb"] = gb
            conf_extra -= 0.05
    # variante en la descripción cuando el título es genérico ("Consola PlayStation 5 (PS5)" + "PS5 Slim Digital")
    if origen == "titulo" and p.familia == "consola":
        catalogo.refinar_variante(p, tt, td, modelo_wallapop)
    # 6) confianza
    conf = (0.9 if origen == "titulo" else 0.6) + conf_extra
    # juego de franquicia con la plataforma: "Pokémon Y (Nintendo 3DS)", "Super Mario Odyssey Switch"
    if origen == "titulo" and p.familia == "consola" and c.pos > 0 and re.match(rf"^\W*(nuevo |precintado |como nuevo )?\W*{estado.FRANQUICIAS}", tt) \
            and not _CONSOLA_PALABRA.search(tt):
        return _vacio(0.8, "juego_franquicia", ["no_es_producto"])
    if not p.explicito:
        conf -= 0.12
    if tax in TAX_JUEGO or tax in TAX_ACCESORIO:
        empieza_bien = re.match(r"^\W*(\W*(nuev[oa]s?|precintad[oa]|sin abrir|oferta|vendo|se vende)\W*)*"
                                r"(sony|nintendo|microsoft|valve|apple|samsung|google|consola|mandos?|xbox|ps[45]|iphone|"
                                r"ipad|galaxy|pixel|steamdeck|playstation|dualsense|joycon)\b", tt)
        if not empieza_bien or p.familia not in ("mando",) and precio is not None and p.suelo and precio < p.suelo:
            return _vacio(0.75, f"taxonomia:{tax}", ["no_es_producto"])
        conf -= 0.15
    barato = precio is not None and p.suelo and precio < p.suelo
    # recambio/accesorio suelto con el nombre del producto: barato + pieza en el título
    if barato and p.familia != "mando":
        pieza = next((m for m in _PIEZA_SUELTA.finditer(tt)
                      if not re.search(r"\b(para|o|y|a)\s+$", tt[max(0, m.start() - 6):m.start()])), None)
        if pieza and not (pieza.group(1).startswith(("mando", "joycon", "controller")) and p.familia == "consola"
                          and precio >= p.suelo * 0.6 and not hay(r"^\W*(mandos?|controller)\b", tt)):
            return _vacio(0.7, f"pieza_suelta:{pieza.group(1)}", ["no_es_producto"])
    # la descripción habla de otra cosa ("Pack Xbox Series X" = dos juegos; "Switch 2 Gengar" = un mando)
    if td and p.familia in ("consola", "movil", "tablet"):
        otra = _DESC_OTRA_COSA.match(td[:120])
        if otra and not re.search(r"\b(consola|movil|telefono|smartphone|tablet|ipad|iphone|sin|con|ni|y|el|la|su|mi)\b",
                                  otra.group(1) or ""):
            if barato:
                return _vacio(0.75, f"descripcion:{otra.group(3)}", ["no_es_producto"])
            conf_extra -= 0.25
    # "pack" sin consola: suelen ser juegos o accesorios
    if barato and p.familia == "consola" and hay(r"\bpack\b", tt) and not hay(r"\bconsola\b|\bconsole\b", tt + " " + td[:200]):
        return _vacio(0.7, "pack_sin_consola", ["no_es_producto"])
    if precio is not None and p.suelo and precio < p.suelo * 0.5:
        conf -= 0.3
    elif precio is not None and p.suelo and precio < p.suelo:
        conf -= 0.12
    # juego con el nombre de la consola al final: "Gran Turismo 7 (PS4)"
    if origen == "titulo" and c.pos > 0 and p.familia == "consola" and re.search(r"\(\s*[^)]*\)\s*$", tt[c.pos - 1:]) \
            and not _CONSOLA_PALABRA.search(tt) and not re.match(r"^\W*(sony|nintendo|microsoft|valve|apple|consola)\b", tt):
        if precio is None or not p.suelo or precio < p.suelo * 2:
            return _vacio(0.75, "juego_por_titulo", ["no_es_producto"])
        conf -= 0.25
    if nicho and p.nicho != nicho:
        conf -= 0.05
    return {"ficha_id": None, "clave": p.clave, "nombre": p.nombre, "nicho": p.nicho, "grado": None, "extras": {},
            "problemas": [], "conf": round(max(0.05, min(conf, 0.98)), 2), "motivo": f"reglas:{origen}", "producto": p}


_LEGO_NO_SET = re.compile(
    r"\b(minifig\w*|microfig\w*|figuras?|llaveros?|revistas?|libros?|cartas|manuales|vitrinas?|expositor\w*|"
    r"caja (de )?(almacenaje|organizadora)|cajas organizadoras|organizador\w*|lampara|reloj|camiseta|mochila|"
    r"peluche|poster|cuadro|taza|piezas|bolsa de piezas|binari|rail\w*|vias|armas|base|bases|placas?|"
    r"compatibles?|tipo lego|similar|no original|alternativ\w*|marca blanca|bloques de construccion|pegatinas|"
    r"puzzle|calendario de adviento usado|boligrafos?|canetas?|pens|lapices|gomas?|estuches?|despertador|linterna|"
    r"llaveros?|imanes?|marcapaginas|bolsas?|ropa|zapatillas|cabezas?|ladrillos sueltos)\b")
_PLATAFORMAS = r"\b(ps[1-5]|xbox( one| 360| series)?|switch2?|wii( u)?|psp|ps vita|3ds|nintendo ds|\bds\b|pc|game ?cube|steam|videojuego|juego para)\b"


def _lego(tt: str, td: str, tax: str | None) -> dict:
    if hay(r"\b(busco|compro)\b", tt):
        return _vacio(0.85, "intencion", ["no_es_producto"])
    prod, info = catalogo.lego(tt, td)
    en_titulo = info.get("origen") == "titulo"
    if (tax in TAX_JUEGO or hay(_PLATAFORMAS, tt)) and not en_titulo:
        return _vacio(0.9, "videojuego_lego", ["no_es_producto"])
    if info.get("origen") in ("varios_titulo",) or (info.get("origen") == "varios_descripcion" and
                                                    hay(r"\blote\b|\bset de \d|\bpack\b|\bcoleccion\b|\b\d+ (sets|lego)\b|\bvarios\b", tt)):
        return _vacio(0.8, "lote_mezclado", ["no_es_producto"])
    falso_t = r"\b(replica|imitacion|compatibles?|tipo lego|no (es )?original|no lego|alternativ\w*|marca blanca|lepin|mould ?king|" \
              r"cada blocks|bloques? (de construccion )?chin\w*)\b"
    falso_d = r"\b(replica de lego|imitacion de lego|no es lego|no son lego|tipo lego|compatibles? con lego|lepin|mould ?king|" \
              r"marca blanca|no (es|son) originale?s?|no original\w*|piezas compatibles)\b"
    if (hay(falso_t, tt) or hay(falso_d, td[:400])) and \
            not hay(r"\b(100 ?%|totalmente|es|son) original(es)?\b|\blego original\b", tt + " " + td[:150]):
        return _vacio(0.8, "lego_no_original", ["no_es_producto"])
    if not en_titulo and hay(r"\b(coleccion|set|pack|lote|conjunto) de \d+\b|^\W*\d+ (sets? )?lego\b|\b\d+ sets\b", tt):
        return _vacio(0.75, "lote", ["no_es_producto"])
    m = _LEGO_NO_SET.search(tt) or (None if en_titulo else
                                     re.match(r"^\W*(minifigura|minifigure|llavero|boligrafo|canetas?)\b", td))
    if m and not en_titulo:
        return _vacio(0.8, f"lego_no_set:{m.group(0)}", ["no_es_producto"])
    if m and en_titulo and m.group(0) in ("compatibles", "compatible", "tipo lego", "no original", "alternativo", "alternativa"):
        return _vacio(0.8, "lego_compatible", ["no_es_producto"])
    if hay(r"\blote\b", tt) and not en_titulo:
        return _vacio(0.75, "lote", ["no_es_producto"])
    if prod is None:
        return _vacio(0.5, "lego_sin_numero")
    # una parte del set ("21330 Solo en Casa - Módulo Cocina", "solo las minifiguras", "bolsa 3"): no es el set
    if hay(r"\bmodulo\b|\bsolo (la |el |los |las )?(minifig\w*|figuras?|instrucciones|piezas|caja|pegatinas)\b|\bparte de\b|\bbolsas? (n|no|num)?\.?\s*\d{1,2}\b", tt):
        return _vacio(0.75, "lego_parcial", ["no_es_producto"])
    # el número va pegado a algo que no es un set ("Minifigura 75192", "1001 pegatinas") al principio del título
    if re.match(r"^\W*(\w+\W+){0,1}?(minifig\w*|pegatinas|llaveros?|figuras?|revistas?|libros?|manuales|cartas)\b", tt):
        return _vacio(0.8, "lego_no_set_titulo", ["no_es_producto"])
    conf = 0.92 if en_titulo else 0.65
    if en_titulo and m:
        conf -= 0.2          # "Minifigura 75192 ..." puede ser solo la figura
    if en_titulo and hay(r"\blote\b", tt):
        conf -= 0.15
    return {"ficha_id": None, "clave": prod.clave, "nombre": prod.nombre, "nicho": "lego", "grado": None, "extras": {},
            "problemas": [], "conf": round(conf, 2), "motivo": f"reglas:lego_{info.get('origen')}", "producto": prod}


# ───────────────────────── Base de datos ─────────────────────────
_cache_fichas: dict[str, int] = {}
_cache_arreglos: tuple[float, list] | None = None


def ficha_id(p: catalogo.Producto) -> int:
    clave = p.clave
    if clave in _cache_fichas:
        return _cache_fichas[clave]
    from ..db import conn
    atributos = {k: v for k, v in p.atributos.items() if v is not None}
    with conn() as c:
        r = c.execute("""insert into fichas (clave, nicho, marca, modelo, variante, nombre, atributos)
                         values (%s,%s,%s,%s,%s,%s,%s::jsonb)
                         on conflict (clave) do nothing returning id""",
                      (clave, p.nicho, p.marca, p.modelo, p.variante, p.nombre, json.dumps(atributos))).fetchone()
        if r is None:
            r = c.execute("select id from fichas where clave=%s", (clave,)).fetchone()
    _cache_fichas[clave] = r["id"]
    return r["id"]


def cargar_arreglos() -> list[dict]:
    global _cache_arreglos
    if _cache_arreglos and time.monotonic() - _cache_arreglos[0] < 300:
        return _cache_arreglos[1]
    try:
        from ..db import conn
        with conn() as c:
            filas = c.execute("select id, nichos, detecta, activo from arreglos").fetchall()
    except Exception as e:     # sin BD (p. ej. tasar sin conexión): sin arreglos
        log.warning("no se pudieron leer arreglos: %s", e)
        filas = []
    _cache_arreglos = (time.monotonic(), [dict(f) for f in filas])
    return _cache_arreglos[1]


_COLUMNAS = """id, nicho, titulo, descripcion, precio, condicion, raw->'taxonomy' as tax,
               raw->'detalle'->'characteristics'->>'text' as caracteristicas,
               (raw->'has_warranty'->>'flag')::boolean as garantia, cp,
               coalesce(raw->'location'->>'country_code', raw->'detalle'->'location'->>'country_code') as pais"""


def _leer_anuncio(c, anuncio_id: str) -> dict | None:
    return c.execute(f"""select {_COLUMNAS} from anuncios where id=%s""", (anuncio_id,)).fetchone()


def _resultado(a: dict, ia_ok: bool) -> dict:
    tax = [t.get("name") for t in (a.get("tax") or []) if isinstance(t, dict)]
    texto = (a["titulo"] or "") + "\n" + (a["descripcion"] or "")
    r = identificar(texto, a["nicho"], titulo=a["titulo"], condicion=a["condicion"], taxonomia=tax,
                    precio=float(a["precio"]) if a["precio"] is not None else None, garantia=a["garantia"],
                    pais=a.get("pais"), cp=a.get("cp"), modelo_wallapop=_modelo_wallapop(a.get("caracteristicas")))
    r["normalizado_por"] = "reglas"
    prod = r.get("producto")
    marcar_precio(r, float(a["precio"]) if a["precio"] is not None else None,
                  mediana_ficha(r["ficha_id"]) if r.get("ficha_id") else None, getattr(prod, "suelo", None))
    # Correcciones de Pau (13/11): las de ESTE anuncio mandan siempre ('pau'); si no tiene, las aprendidas de
    # anuncios casi iguales ('aprendido:<id>'). Así la renormalización nunca pisa lo que Pau corrigió.
    from ..correcciones import superponer
    r = superponer(a, r)
    if ia_ok and r["conf"] < UMBRAL_DUDOSO and r.get("normalizado_por") == "reglas":
        from . import ia
        mejor = ia.revisar(a, r)
        if mejor is not None:
            r = mejor
    return r


def _modelo_wallapop(caracteristicas: str | None) -> str | None:
    """«As good as new · Sony · PlayStation 5 Slim Digital · White» → «PlayStation 5 Slim Digital» (el 3.er campo)."""
    if not caracteristicas:
        return None
    partes = [x.strip() for x in caracteristicas.split("·")]
    return partes[2] if len(partes) >= 3 else None


_cache_medianas: dict[int, tuple[float, float | None]] = {}
PRECIO_INCOHERENTE = 0.25     # por debajo del 25 % de la mediana de su ficha ⇒ sospechoso


def mediana_ficha(fid: int) -> float | None:
    """Mediana más reciente de la ficha (tabla precios de mercado, con ≥ 3 comparables). Caché de 10 min."""
    hit = _cache_medianas.get(fid)
    if hit and time.monotonic() - hit[0] < 600:
        return hit[1]
    med = None
    try:
        from ..db import conn
        with conn() as c:
            f = c.execute("""select mediana from precios where ficha_id=%s and mediana is not null and n_comparables >= 3
                             order by fecha desc, (grado='*') desc, n_comparables desc limit 1""", (fid,)).fetchone()
        med = float(f["mediana"]) if f else None
    except Exception as e:
        log.warning("sin mediana de ficha %s: %s", fid, e)
    _cache_medianas[fid] = (time.monotonic(), med)
    return med


def marcar_precio(r: dict, precio: float | None, mediana: float | None, suelo: float | None) -> dict:
    """Marca `precio_incoherente` y baja conf si el precio no cuadra con el producto. No descarta."""
    if precio is None or not r.get("clave") or "no_es_producto" in r["problemas"]:
        return r
    # Las dos referencias a la vez: la mediana de la ficha puede estar contaminada por los propios cebos (Galaxy S23
    # «a 70 €» → mediana 71 → nada parecía raro; auditoría 12/11), el suelo del catálogo no.
    raro, ref = False, None
    if mediana and precio < mediana * PRECIO_INCOHERENTE:
        raro, ref = True, f"mediana {mediana:.0f}"
    elif suelo and precio < suelo * 0.5:
        raro, ref = True, f"suelo {suelo:.0f}"     # mitad del precio mínimo creíble
    if raro:
        if "precio_incoherente" not in r["problemas"]:
            r["problemas"] = r["problemas"] + ["precio_incoherente"]
        r["conf"] = round(min(r["conf"] * 0.6, 0.45), 2)
        r["motivo"] = f"{r.get('motivo')}|precio_incoherente({ref})"
    return r


def _escribir(c, anuncio_id: str, r: dict) -> None:
    c.execute("""update anuncios set ficha_id=%s, grado=%s, extras=%s::jsonb, problemas=%s::jsonb, arreglable=%s::jsonb,
                        conf_norm=%s, normalizado_por=%s, normalizado_en=now(), norm_version=%s
                 where id=%s""",
              (r["ficha_id"], r["grado"], json.dumps(r["extras"]), json.dumps(r["problemas"]),
               json.dumps(r.get("arreglable") or []), r["conf"], r.get("normalizado_por", "reglas"), VERSION, anuncio_id))


def _ia_disponible() -> bool:
    from . import ia
    return ia.disponible()


def normalizar_anuncio(anuncio_id: str) -> dict:
    """Normaliza un anuncio y lo escribe. Devuelve el resultado (sin el objeto producto)."""
    from ..db import conn
    with conn() as c:
        a = _leer_anuncio(c, anuncio_id)
        if a is None:
            raise KeyError(f"anuncio {anuncio_id} no existe")
    r = _resultado(a, _ia_disponible())
    with conn() as c:
        _escribir(c, anuncio_id, r)
    r.pop("producto", None)
    return r


def normalizar_pendientes(limite: int = 500) -> int:
    """Normaliza anuncios sin normalizar, los que cambiaron de texto/condición (el trigger pone
    normalizado_en a NULL) y los hechos por reglas de una versión anterior. Devuelve cuántos."""
    from ..db import conn
    from ..salud import fallo
    with conn() as c:
        ids = [f["id"] for f in c.execute(
            """select id from anuncios where normalizado_en is null
               union all
               (select id from anuncios where normalizado_en is not null
                       and (normalizado_por = 'reglas' or normalizado_por like 'aprendido:%%')
                       and coalesce(norm_version, 0) < %s limit %s)
               limit %s""", (VERSION, limite, limite)).fetchall()]
    if not ids:
        return 0
    ia_ok = _ia_disponible()
    hechos = 0
    with conn() as c:
        filas = c.execute(f"""select {_COLUMNAS} from anuncios where id = any(%s)""", (ids,)).fetchall()
    for a in filas:
        try:
            r = _resultado(a, ia_ok)
            with conn() as c:
                _escribir(c, a["id"], r)
            hechos += 1
        except Exception as e:      # un anuncio raro no para el lote
            log.exception("normalizar %s", a["id"])
            fallo("normalizar", f"{a['id']}: {e!r}")
    return hechos
