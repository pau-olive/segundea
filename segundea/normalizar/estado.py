"""Estado del anuncio: grado A-D, problemas que excluyen, extras y arreglos aplicables.
Todo por reglas sobre el texto ya limpio (`texto.limpiar`)."""
import re

from .texto import NUM, buscar_afirmado, hay, negado, numero  # noqa: F401

# Condición de Wallapop → grado
GRADO_CONDICION = {
    "new": "A", "as_good_as_new": "A", "good": "B", "fair": "C", "has_given_it_all": "D",
    # por si llega en español o con otras formas
    "nuevo": "A", "como_nuevo": "A", "en_buen_estado": "B", "en_condiciones_aceptables": "C", "lo_ha_dado_todo": "D",
}
ORDEN = "ABCD"


def peor(a: str | None, b: str | None) -> str | None:
    if a is None:
        return b
    if b is None:
        return a
    return a if ORDEN.index(a) >= ORDEN.index(b) else b


# Señales de texto. Cada una: (patrón, grado). Las de defecto se miran con negación.
NUEVO_FUERTE = r"\bprecintad[oa]s?\b|\bsin abrir\b|\bsin desprecintar\b|\bsellad[oa]\b|\ba estrenar\b|\bsin estrenar\b|" \
               r"\bnuev[oa]s? sin usar\b|\bsin usar\b|\bnunca usad[oa]\b|\b0 ciclos\b|\bsin uso\b|\bcaja cerrada\b|" \
               r"\bsigillat[oa]\b|\bmai aperto\b|\bnuovo\b|\bbrand new\b|\bsealed\b|" \
               r"\b(producto|articulo|totalmente|completamente|es|esta) nuev[oa]\b(?!\s*(modelo|version|generacion))"
# "NUEVO" en el título (no "como nuevo", "semi nuevo", "nuevo modelo")
NUEVO_TITULO = r"(?<!como )(?<!casi )(?<!semi )(?<!semi-)(?<!practicamente )\bnuev[oa]s?\b(?!\s*(modelo|version|generacion|edicion|precio|estado))"
COMO_NUEVO = r"\bcomo nuev[oa]s?\b|\bimpecables?\b|\bpracticamente nuev[oa]\b|\bcasi nuev[oa]\b|\binmaculad[oa]\b|" \
             r"\bimpolut[oa]\b|\bperfecto estado estetico\b|\bestado de (vitrina|exposicion)\b|\bni (una )?marca\b|" \
             r"\bsin (ninguna )?(marca|senal|signo)s? de uso\b|\bestetica(mente)? perfect"
BUEN_ESTADO = r"\b(buen|perfecto|excelente|muy buen|optimo|genial) estado\b|\bestado (perfecto|excelente|bueno|muy bueno)\b|" \
              r"\bpoco uso\b|\bfunciona (perfectamente|perfecto|a la perfeccion|bien)\b"
# (patrón, grado que impone) — se ignoran si van negados ("sin golpes", "ni un arañazo")
DEFECTOS = [
    (r"\b(pequen[oa]s?|leves?|ligeros?|minimos?|minimas?|pequenitos?|alguna?s?|muy poco visibles?|inapreciables?|"
     r"apenas)\s+(senales|marcas|rayad\w*|rayon\w*|rayas?|aranazos?|aranacitos?|rozaduras?|roces?|golpes?|golpecitos?|"
     r"desgastes?|detalles?|marquitas?)\b", "B"),
    (r"\b(marcas|senales|signos) (normales )?de uso\b|\bdesgaste (normal|propio)\b|\buso normal\b|\bmarquitas?\b|"
     r"\brozaduras?\b|\broces?\b", "B"),
    (r"\brayad[oa]s?\b|\brayon(es|cito|citos)?\b|\brayas?\b|\baranazos?\b|\baranacitos?\b|\bgolpes?\b|\bgolpecitos?\b|"
     r"\bdesconchad\w*\b|\bdesgastad[oa]\b|\bdesgaste\b|\bpicad[oa]s?\b|\bsucio\b|\bamarillent\w*\b|\bdetalles? esteticos?\b|"
     r"\bfaltan? (algunas? |unas? )?piezas?\b|\bincomplet[oa]\b|\bbateria (al |del )?([4-6]\d)\s*%|\b([4-6]\d)\s*% (de )?bateria\b", "C"),
    (r"\bmuy usad[oa]\b|\bbastante usad[oa]\b|\bmuy rayad\w*\b|\b(lo|la) ha dado todo\b|\bgrietas?\b|\bagrietad[oa]\b|"
     r"\brajad[oa]\b|\bfisurad[oa]\b|\btrasera rota\b|\btapa (trasera )?rota\b|\brot[oa]s?\b|\bdrift\b|\bfalla\b|\bfallo\b|"
     r"\bmancha en (la )?pantalla\b|\bpixel(es)? muerto",
     "D"),
]
_POSITIVO_TRAS = re.compile(r"^.{0,25}\b(perfect\w*|bien|impecable|funcionan? perfect\w*|sin problema)")


_PIEZA_DELANTE = re.compile(r"\b(cables?|camaras?|pantallas?|baterias?|mandos?|fundas?|cargador\w*|carcasas?|joysticks?|sticks?|"
                            r"protector\w*|tapa|altavoz|auriculares|correas?|dock|base|accesorios)\b[^.;\n]{0,30}$")


def _nuevo_del_producto(texto: str) -> bool:
    """¿Hay un "precintado / a estrenar / está nuevo" que se refiera al producto (no a una pieza)?"""
    for m in re.finditer(NUEVO_FUERTE, texto):
        if negado(texto, m.start(), 9):
            continue
        if _PIEZA_DELANTE.search(texto[max(0, m.start() - 35):m.start()]):
            continue                            # "la cámara se cambió, es nueva", "cable completamente nuevo"
        return True
    return False


# ───── Topes de grado por el texto (auditoría 12/11: «Pantalla y batería sustituidas» salía grado A) ─────
_PIEZA = r"(pantalla|pantallas|bateria|baterias|camara|camaras|carcasa|tapa trasera|trasera|chasis|cristal trasero|" \
         r"lcd|display|modulo|placa|face ?id|altavoz|puerto de carga)"
_SUSTITUIDA = re.compile(
    rf"\b{_PIEZA}\b(\s+(y|e)\s+(la |el )?{_PIEZA})?\s+([\w%]+\s+){{0,2}}?(cambiad[oa]s?|sustituid[oa]s?|reemplazad[oa]s?|"
    r"reparad[oa]s?|nuev[oa]s? (no original|compatible|generic\w*)|no original(es)?|compatibles?|generic[oa]s?|"
    r"de (otra marca|repuesto|segunda mano))\b|"
    rf"\b(cambio|cambie|cambiamos|cambiada|cambiado|cambiadas|sustitucion|sustitui|reemplazo|reemplace|"
    r"se (le )?(ha )?cambiado|se (le )?cambio|le (he |hemos )?cambiado|he cambiado|le cambie|hemos cambiado|"
    rf"se ha sustituido|le (han )?(cambiado|puesto))\s+(de\s+)?(la |el |las |los |una |un )?(\w+\s+)?{_PIEZA}\b")
# "original" que cuenta: de la marca, servicio oficial o la pieza dicha original ("batería original recién cambiada",
# "cambiada por una original"). NO cuentan "por una igual que la original", "entrego la original" ni "compatible".
_ORIGINAL_FUERTE = re.compile(
    r"\b(original(es)? (de|por) (apple|samsung|google|sony|nintendo)|(servicio tecnico|sat|taller|tienda|servicio) oficial|"
    r"oficial de (apple|samsung)|(dependiente|tecnico|servicio|tienda|sat|genius) de apple|en (la )?apple( store)?|por apple|"
    r"apple store|genuin\w*|apple ?care|(piezas?|repuestos?|recambios?) (original|oficial)(es)?|"
    r"(pantalla|bateria|camara|carcasa|tapa trasera) (original|oficial)(es)?|"
    r"(cambiad[oa]s?|sustituid[oa]s?|reemplazad[oa]s?) (por (una|otra|uno|otro) )?original(es)?|por (una|otra|uno|otro) original)\b")
_NO_ORIGINAL = re.compile(r"\bno (es |son )?original\w*|\bcompatibles?\b|\bgeneric\w*|\b(igual|parecid[oa]|similar) (que|q|a) "
                          r"(la |el )?original|\b(como|que|q) (la |el )?original|\bentrego (tambien )?(la |el )?original|"
                          r"\bcalidad original|\btipo original|\bno oficial\w*|\baftermarket|\bcopia\b")
_BATERIA_MALA = re.compile(
    r"\bbateria\b[^.;\n]{0,20}\b(mala|regular|baja|degradad[oa]|gastad[oa]|tocad[oa]|floja|deteriorad[oa]|justa|al limite|"
    r"(necesita|requiere|pide) (un )?(cambio|cambiarse|mantenimiento|servicio)|para cambiar|hay que cambiar\w*|"
    r"(en|con) (aviso de )?(servicio|mantenimiento)|dura poco|no dura|se (descarga|gasta) (rapido|enseguida|pronto))\b|"
    r"\b(salud|condicion|estado) de (la )?bateria (es )?(mala|regular|baja|justa)\b|"
    r"\b(precio|rebajad[oa]|barat[oa]|vend[oe]|vende)\b[^.;\n]{0,30}\bpor (la |el estado de la |la condicion de la )?"
    r"(salud de (la )?)?bateria\b|\b(necesita|requiere|hay que hacerle|le hace falta) (un )?(cambio de )?bateria\b|"
    r"\b(cambiar|cambiarle) la bateria\b")
_PCT_BATERIA = re.compile(r"\b(?:bateria|bat\.?|salud(?: de (?:la )?bateria)?|condicion de (?:la )?bateria)\s*(?:al|del|de|:|-|\s)*\s*"
                          r"(\d{2,3})\s*%|\b(\d{2,3})\s*%\s*(?:de\s*)?(?:la\s*)?(?:bateria|bat\b|salud|de salud)")


def pieza_no_original(texto: str) -> re.Match | None:
    """Mención de una pieza sustituida que no consta como original de la marca (pantalla, batería, cámara...).
    Ante la duda ("pantalla y batería sustituidas") se trata como no original."""
    for m in _SUSTITUIDA.finditer(texto):
        if negado(texto, m.start(), 12):
            continue                            # "nunca se ha cambiado la pantalla"
        if re.search(r"\b(nunca|jamas)\b[^.;\n]{0,25}$", texto[max(0, m.start() - 25):m.start()]):
            continue
        # la cláusula entera (hasta el siguiente punto o línea): ¿dice que es original de la marca?
        ini = max(texto.rfind(".", 0, m.start()), texto.rfind("\n", 0, m.start())) + 1
        fin = min([x for x in (texto.find(".", m.end()), texto.find("\n", m.end())) if x >= 0] or [len(texto)])
        if re.search(r"\b(protector\w*|cristal templado|funda|mica)( de)?\s*$", texto[max(0, m.start() - 20):m.start()]):
            continue                            # "protector de pantalla de repuesto"
        clausula = texto[ini:fin]
        if _ORIGINAL_FUERTE.search(clausula) and not _NO_ORIGINAL.search(clausula):
            continue
        return m
    return None


# 13/11 (chollos «fiables» de Valencia): frases de pieza cambiada que no cazaba _SUSTITUIDA
_PIEZA_CAMBIADA_EXTRA = re.compile(
    r"\bpantalla nueva\b|\b(original(es)?|todo original)\b[^.;\n]{0,15}\b(excepto|salvo|menos|menos la|excepto la)\b"
    r"[^.;\n]{0,6}\b(pantalla|bateria|camara|tapa)\b|\b(excepto|salvo|menos) (la )?(pantalla|bateria)\b|"
    # 13/11 (2.ª revisión): «La pantalla no es la original», «no es la batería original», «pieza desconocida»
    rf"\b{_PIEZA}\b (no es|no son|no esta|no viene) (la |el |las |los |de )?(original|oficial|de (apple|origen|fabrica|serie))\w*|"
    rf"\bno (es|son|tiene|lleva) (la |el |su |sus |las |los )?{_PIEZA} original\w*|"
    r"\b(pieza|bateria|pantalla|camara) (desconocida|no genuina)\b|\bmensaje de (pieza|bateria|pantalla)\b")
_ROTO = r"(rot[oa]s?|roturas?|grietas?|agrietad[oa]s?|rajad[oa]s?|rajas?|fisura\w*|partid[oa]s?|quebrad[oa]s?|astillad[oa]s?|" \
        r"estallad[oa]s?|reventad[oa]s?|fracturad[oa]s?|fracturas?)"
_ROTO_RE = re.compile(rf"\b{_ROTO}(?!\w)")
_TRASERA_ROTA = re.compile(
    rf"\b(cristal|cristales|tapa|parte|vidrio|cara) traser[oa]s?\b[^.;\n]{{0,40}}\b{_ROTO}(?!\w)|"
    rf"\btrasera (esta |un poco |algo )?{_ROTO}(?!\w)|\b{_ROTO} (en )?(el |la )?(cristal |tapa |parte )?traser[oa]\b")
# Cristal delantero roto aunque no diga «pantalla»: «cristal trasero con roturas visibles y delantero»
_DELANTERO_ROTO = re.compile(
    rf"\b(cristal|vidrio|parte|cara) (delanter[oa]|frontal)\b[^.;\n]{{0,40}}\b{_ROTO}(?!\w)|"
    rf"\b{_ROTO}\b[^.;\n]{{0,30}}\b(y|e) (el |la |en el |en la )?(delanter[oa]|frontal)\b")


def _cristal_roto_valido(texto: str, m: re.Match) -> bool:
    antes = texto[max(0, m.start() - 22):m.start()]
    if re.search(r"\b(protector\w*|templad\w*|funda|carcasa|mica|caja)\b[^.;\n]{0,15}$", antes) or \
            re.search(r"\b(caja|funda|embalaje|protector\w*|templad\w*|mica|estuche)\b", m.group(0)):
        return False                            # «el protector trasero está roto», «la parte trasera de la caja»
    r = _ROTO_RE.search(m.group(0))
    if r and negado(texto, m.start() + r.start(), 30):
        return False                            # «parte trasera y cámaras impecables, sin golpes ni roturas»
    return not negado(texto, m.start(), 12)


def cristal_trasero_roto(texto: str) -> re.Match | None:
    """«Cristal trasero con roturas», «parte trasera agrietada» (afirmado, no de la caja ni del protector)."""
    return next((m for m in _TRASERA_ROTA.finditer(texto) if _cristal_roto_valido(texto, m)), None)


def tope_grado(texto: str) -> tuple[str | None, str | None]:
    """(peor grado posible, motivo) por lo que dice el texto, aunque Wallapop diga «como nuevo»:
      pieza sustituida no original ⇒ como mucho C · batería < 70 % o «mala» ⇒ C · batería < 80 % ⇒ B."""
    if cristal_trasero_roto(texto):
        return "D", "trasera_rota"              # 13/11: «cristal trasero con una pequeña rotura»
    if pieza_no_original(texto) or buscar_afirmado(_PIEZA_CAMBIADA_EXTRA, texto, 12):
        return "C", "pieza_no_original"
    pcts = [int(m.group(1) or m.group(2)) for m in _PCT_BATERIA.finditer(texto)]
    pcts = [x for x in pcts if 40 <= x <= 100]
    if pcts and min(pcts) < 70:
        return "C", "bateria_baja"
    if buscar_afirmado(_BATERIA_MALA, texto, 12):
        return "C", "bateria_mala"
    if pcts and min(pcts) < 80:
        return "B", "bateria_menor_80"
    return None, None


def grado(texto: str, condicion: str | None) -> tuple[str | None, str]:
    """(grado, origen). origen: 'condicion', 'texto', 'condicion+texto' o 'supuesto' (B por defecto).
    Encima se aplica `tope_grado` (pieza no original, batería): el grado nunca es mejor que ese tope."""
    g, origen = _grado(texto, condicion)
    tope, _ = tope_grado(texto)
    if g is not None and tope and peor(g, tope) != g:
        return tope, (origen + "+tope" if origen != "supuesto" else "texto+tope")
    return g, origen


def _grado(texto: str, condicion: str | None) -> tuple[str | None, str]:
    base = GRADO_CONDICION.get((condicion or "").strip().lower())
    defecto = None
    for pat, g in DEFECTOS:
        for m in re.finditer(pat, texto):
            if negado(texto, m.start()):
                continue
            if g != "B" and re.search(r"\b(protector\w*|funda|caja|estuche|embalaje|cristal templado|blister)\b[^.;\n]{0,25}$",
                                      texto[max(0, m.start() - 30):m.start()]):
                continue                        # "la caja está un poco rota", "el protector picado"
            if g != "B" and re.search(r"^[^.;\n]{0,60}\b(es|era|son) (el |del |en el )?(cristal|vidrio|protector)\w*( templado)?\b",
                                      texto[m.end():m.end() + 80]):
                continue                        # «grietas en la pantalla pero es el cristal templado»
            if g == "D" and m.group(0).startswith("drift") and hay(r"anti-?\s*$|\btmr\b", texto[max(0, m.start() - 6):m.start()]):
                continue
            defecto = peor(defecto, g)
            break
    # en las frases positivas solo cuenta la negación inmediata ("no está como nuevo"), no la de
    # una lista anterior ("sin golpes ni arañazos, como nueva")
    titulo = texto.split("\n", 1)[0]
    mt = buscar_afirmado(NUEVO_TITULO, titulo, 9)
    if mt and re.search(r"\b(mandos?|joysticks?|sticks?|bateria|pantalla|funda|cargador|cables?|carcasa|tmr|\w+ nuevo)\s+(\w+\s+)?$",
                        titulo[max(0, mt.start() - 25):mt.start()]):
        mt = None                               # "PS5 con mando nuevo": lo nuevo es el mando
    nuevo = mt is not None or _nuevo_del_producto(texto)
    como_nuevo = buscar_afirmado(COMO_NUEVO, texto, 9) is not None
    bueno = buscar_afirmado(BUEN_ESTADO, texto, 9) is not None
    if nuevo and defecto in (None, "B"):
        return "A", "condicion+texto" if base else "texto"
    if base:
        g = peor(base, defecto) if defecto else base
        return g, "condicion+texto" if g != base else "condicion"
    if defecto:
        if defecto == "B" and como_nuevo:
            return "A", "texto"
        return defecto, "texto"
    if como_nuevo:
        return "A", "texto"
    if bueno:
        return "B", "texto"
    return "B", "supuesto"


# ───────────────────────── Problemas ─────────────────────────
# Lo estético tras "todo funciona menos ..." no es avería: "funciona perfectamente salvo un pequeño rayón"
_COSMETICO = (r"(?!(\s+(que|che|un|una|uno|unos|unas|algun\w*|pequen\w*|piccol\w*|leves?|liger\w*|po|qualche|alguns?|umas?|"
              r"some|small|minor|a|la|el|il|lo|o|os|as|los|las|the|le|les|de|di|del|dei))*"
              r"\s+(rayon\w*|rayad\w*|rayas?|aranaz\w*|marcas?|golpe\w*|detalle\w*|desgast\w*|roce\w*|rozadur\w*|"
              r"graffi\w*|segn\w*|riscos?|arranh\w*|scratch\w*|estetic\w*|caja|scatola|caixa|box|bateria|batteria))")
_PIEZA_ESENCIAL = r"(disco duro|disco (rigido|fisso)|hard ?(disk|drive)|hdd|ssd|placa base|scheda madre|motherboard|" \
                  r"lector( de discos?)?|ventilador|ventola|fuente( de alimentacion)?|memoria interna)"
_AVERIA_OTRAS = (
    # "no funcionan", "ha dejado de funcionar"
    r"\bno funcionan\b|\bdejad[oa]s? de funcionar\b|"
    # portugués: "os botões R e ZL não estão a funcionar"
    r"\bnao (esta|estao) a funcionar\b|\bnao (esta|estao) funcionando\b|\bnao funcionam\b|\bcom (defeito|avaria)\b|"
    r"\bestragad[oa]s?\b|\bdefeituos[oa]s?\b|"
    # italiano / inglés / francés
    r"\bnon funzionano\b|\bdifettos[oa]\b|\bdanneggiat[oa]\b|"
    r"\bdoesn ?t work\b|\bdon ?t work\b|\bfaulty\b|\bdefective\b|\bne (marche|fonctionne(nt)?) pas\b|"
    r"\ben panne\b|\bdefectueu(x|se)\b|"
    # "funciona todo menos ...", "funziona tutto tranne altoparlante", "everything works except"
    r"\b(funciona|funziona|fonctionne|works?) (todo |tutto |tudo |tout |everything )?(bien |bene |bem |perfectamente |"
    r"perfettamente |perfeitamente |perfectly |fine )?(excepto|menos|salvo|tranne|eccetto|exceto|sauf|except|but)\b" + _COSMETICO + "|"
    r"\b(todo|tutto|tudo|tout|everything) (funciona|funziona|fonctionne|works?) (bien |bene |bem |perfectamente |"
    r"perfettamente |perfeitamente |perfectly |fine )?(excepto|menos|salvo|tranne|eccetto|exceto|sauf|except|but)\b" + _COSMETICO + "|"
    # le falta una pieza esencial: "le falta disco duro", "sin disco duro", "manca l'hard disk"
    r"\b(le |les )?faltan? (el |la |los |las |su )?" + _PIEZA_ESENCIAL + r"\b|"
    r"\bsin (el |su )?(disco duro|hdd|ssd|placa base)\b|"
    r"\b(falta|faltam|sem) (o |a |os |as )?(disco (rigido|duro)|hdd|ssd|placa( base)?)\b|"
    r"\b(manca|mancano|senza) (il |la |lo |l )?(disco (rigido|fisso)|hard ?disk|hdd|ssd|scheda madre)\b|"
    r"\b(missing|without|no) (the )?(hdd|ssd|hard (drive|disk)|motherboard)\b|"
    # necesita reparación: "requiere limpieza de ventilador y cambio de raíles", "needs repair"
    r"\b(requiere|necesita|necesitaria|precisa( de)?|le hace falta|necessita( di)?|ha bisogno di|needs?|requires?)\b"
    r"[^.;\n]{0,40}?\b(cambi(o|ar|arle|arla)|sustitu\w*|reparar|reparacion|arregl\w*|soldar|soldadura|recambio|"
    r"riparar\w*|riparazione|sostitu\w*|reparacao|arranj\w*|repair\w*|replac\w*|fix\w*)\b"
    # cambiar la batería o la pasta térmica es mantenimiento (va en extras/arreglos), no avería
    r"(?!\s*(de |la |el |su |le |the )*(bateria|batteria|battery|pasta))"
)
# Averías que faltaban (auditoría 12/11 de las oportunidades visibles)
_AVERIA_EXTRA = (
    # mandos / Joy-Con que no responden: "se encienden las luces, pero no responden"
    r"\b(joycon|mandos?|controller\w*|dualsense|dualshock\w*)\b[^.;\n]{0,60}\bno (responden?|conectan?|se conectan?|"
    r"sincroniza\w*|se sincroniza\w*|empareja\w*|se empareja\w*|(los|lo|la|las) (reconoce|detecta)\w*|funcionan?)\b|"
    r"\bno (responden|se conectan|sincronizan|se sincronizan|emparejan|se emparejan)\b|"
    r"\b(con|tiene|tienen|hay|presenta|presentan) (un |algun |algunos |unos |el |este )?(pequeno |ligero |leve )?"
    r"problemas? (de|con|en|al) (la |el |los |las )?(conexion|conectividad|sincroniza\w*|carga|cargar|imagen|sonido|audio|"
    r"lectura|leer|encendido|encender|temperatura|calentamiento|pantalla|joycon|mandos?|bateria|software|placa|wifi|"
    r"bluetooth|senal|hdmi|lector|ventilador|conectar|configura\w*|camara|microfono|altavoz|tactil|face ?id|botones?)\b|"
    r"\bse queda (bloquead[oa]|colgad[oa]|pillad[oa]|congelad[oa]|trabad[oa])\b|"
    r"\bno se (exactamente |muy bien |bien )?(cual|que|de que) es el (problema|fallo|error|defecto)\b|"
    r"\b(desconozco|no se) (el|que) (problema|fallo) (que )?tiene\b|"
    # "fallo en la placa base que hay que reparar"
    r"\bhay que (repararl\w*|reparar\w*|arreglarl\w*|arreglar\w*)\b|\bfallos? (en|de) (la )?placa( base)?\b|"
    r"\bplaca (base )?(con fallo|tocada|danada|averiada|quemada)\b|"
    # pantalla que "se va", parpadea, se apaga (3DS: "la pantalla superior si la mueves mucho, se va algunas veces")
    r"\bpantalla\b[^.;\n]{0,50}\bse (va|apaga|corta|pone (negra|en negro|en blanco|blanca)|queda (en )?(negro|negra|blanco|blanca))\b|"
    r"\b(imagen|pantalla|pantallas) (parpadea\w*|hace cosas raras|se corta|va y viene|tiembla)\b|\bparpadeo\b|"
    # manchas y puntos en la pantalla (fugas del OLED, píxeles muertos): crecen y obligan a cambiarla
    r"\b(manchas?|puntos?|pixel\w*|sombras?|quemad\w*|burn ?-?in|lineas?|rayas? de colou?r\w*|franjas?)\b[^.;\n]{0,30}\b(en|de) "
    r"(la |el )?(pantalla|display|lcd|panel)\b|"
    r"\b(pantalla|display|lcd|panel)\b[^.;\n]{0,30}\b(mancha\w*|un punto|punto (negro|blanco|verde|rosa|morado|muerto|de luz)|"
    r"pixel\w* muert\w*|quemad\w*|burn ?-?in|lineas? (verdes?|rosas?|verticales?|horizontales?|de colou?r\w*))\b|"
    r"\bmanchas? (negras?|oscuras?|blancas?|de tinta|amarill\w*|morad\w*)\b(?![^.;\n]{0,25}\b(carcasa|trasera|tapa|caja|funda|chasis|marco|ocultar|tapar|tapan|esconder|fotos?|imei|datos))|"
    # cámara que vibra u oscila ("oscilación en la imagen al usar la cámara con el zoom")
    r"\b(oscila\w*|vibra\w*|tiembla|temblor\w*|zumbido|ruido)\b[^.;\n]{0,40}\b(camara|zoom|lente|objetivo|estabiliza\w*)\b|"
    r"\b(camara|zoom|lente|objetivo|estabilizador)\b[^.;\n]{0,40}\b(vibra|tiembla|oscila\w*|hace (un )?ruido|zumba|no enfoca|"
    r"desenfoca\w*|borros\w*)\b|"
    # 13/11: «cámaras aveces fallan se quedan en negro», «el altavoz va mal»
    r"\b(face ?id|touch ?id|camaras?|altavoz|altavoces|microfono|wifi|bluetooth|lector|puerto( de carga)?|botones?|sonido|"
    r"audio|tactil|vibracion|gatillos?|joysticks?|sticks?|cobertura|senal|sim|gps|nfc|flash|linterna)\b[^.;\n]{0,30}"
    r"\b(fallan?|fallaba|fallando|se quedan? en negro|se cuelgan?|van? mal|funcionan? mal|funcionan? a ratos)\b|"
    # «sin face», «sin sonido», «sin cobertura»: la función falta (no es «sin golpes»)
    r"\bsin (face ?id|touch ?id|sonido|audio|cobertura|senal|wifi|bluetooth|vibracion|tactil|imagen|camara (trasera|delantera|frontal))\b"
)
PROBLEMAS = {
    "no_enciende": r"\bno (enciende|arranca|prende|da (senal|imagen)|se enciende|inicia)\b|\bse queda en el logo\b|"
                   r"\bbucle de reinicio\b|\bbootloop\b|\bpantalla (en )?negra\b|\bmuert[oa]\b",
    "para_piezas": r"\bpara piezas\b|\bpara despiece\b|\bdespiece\b|\bpara reparar\b|\ba reparar\b|\bparar reparar\b|"
                   r"\baveriad[oa]\b|\bestropead[oa]\b|\binservible\b|\bpara recambios?\b|\bextraccion de piezas\b|"
                   r"\bpara sacar (las )?piezas\b|\baprovechar (las )?piezas\b|"
                   # 13/11: «iPhone 17 Pro Max para repuesto, leer bien solo para repuesto» (no «ideal como repuesto»)
                   r"(?<!ideal )(?<!perfecto )(?<!sirve )\bpara repuestos?\b|\bsolo (para )?repuestos?\b|"
                   # otros idiomas (Wallapop también saca anuncios de Italia y Portugal)
                   r"\bnon funzionante\b|\bnon funziona\b|\bnon si accende\b|\bguast[oa]\b|\bper ricambi\b|"
                   r"\bpezzi di ricambio\b|\brott[oa]\b|\bnao (funciona|liga)\b|\bavariad[oa]\b|\bpara pecas\b|"
                   r"\bnot working\b|\bfor parts\b|\bbroken\b|\bne fonctionne pas\b|\bhors service\b|\bpour pieces\b|"
                   r"\bda riparare\b|\bper pezzi\b|\bpara (arranjar|reparacao|reparar)\b|\bto repair\b|\bfor repair\b|"
                   r"\ba reparer\b|\bspares or repairs?\b",
    "pantalla_rota": r"\bpantalla (esta |un poco |algo |ligeramente |totalmente |completamente )?(rota|rajada|agrietada|partida|"
                     r"quebrada|astillada|estallada|fisurada|danada|con (grietas?|lineas|rayas de color|manchas)|no funciona)\b|"
                     r"\b(rota|rajada|agrietada|partida) (la )?pantalla\b|\bcristal (roto|rajado|agrietado)\b|"
                     r"\b(lcd|display|tactil) (roto|rota|no funciona)\b|\bpantalla totalmente inutilizable\b|"
                     r"\bpantalla con (roturas?|golpes? fuertes?|grietas?|fracturas?|fisuras?|rajas?|rajadas?)\b|"
                     r"\broturas? (visibles? )?en (la )?pantalla\b|\brotura de (la )?pantalla\b|"
                     # "Pantalla con fracturas, se ha puesto un protector" (auditoría 12/11)
                     r"\bpantalla (esta |un poco |algo )?(fracturad[oa]|fisurad[oa])\b|\bfracturas? en (la )?pantalla\b|"
                     # 13/11: «una fisura en la pantalla», «pantalla con una pequeña grieta»
                     r"\b(fisura|grieta|raja|rotura|fractura)s? (en|de) (la )?pantalla\b|"
                     r"\bpantalla (con|tiene) (una |un |alguna |algunas |pequena |pequenas |leve |ligera |minima )*"
                     r"(fisura|grieta|raja|rotura|fractura)s?\b",
    "icloud": r"\b(bloqueo|bloqueado|bloqueada|cuenta) (de |por |con )?icloud\b|\bicloud (bloqueado|activo|puesto|vinculado|activado)\b|"
              r"\bdesbloqueo (de )?icloud\b|\bnecesita desbloqueo\b|\bactivation lock\b|\bbloqueo de activacion\b|"
              r"\bfrp\b|\bcuenta google (bloqueada|vinculada)\b|\bbloquead[oa] (por|a) (la )?cuenta\b|\bimei bloqueado\b|"
              r"\blista negra\b|\breportado\b|\bbloqueado por robo\b|\bmdm\b|\btiene (contrasena|codigo|clave|patron)\b|"
              r"\bbloqueado (con|por) (contrasena|codigo|patron)\b|\bno (me )?(se|acuerdo de) (la )?(contrasena|codigo)\b|"
              # 13/11: «sin caja sin cargador blocado»; «bloqueado» a secas en un móvil/consola es un bloqueo
              r"\bblocad[oa]s?\b|\bbloquead[oa]s?\b(?! (de |por |con )?(ofertas|mensajes|usuarios|chats?))|"
              r"\b(icloud|apple ?id) (bloquead\w*|activ\w*|vinculad\w*|asociad\w*|puest\w*|iniciad\w*)\b|\blocked\b|\bbloccat[oa]\b",
    "mojado": r"\bmojad[oa]\b|\bse (me |le )?(cayo|callo|mojo) (al|en el|en la) (agua|mar|vater|water|piscina|retrete)\b|"
              r"\boxidad[oa]\b|\bdanos? por (agua|liquido|humedad)\b|\bcontacto con (agua|liquido)\b|\bhumedad\b",
    "sin_probar": r"\bsin probar\b|\bno (lo |la )?(he )?probad[oa]\b|\bno (se|sabemos|sabria decir) si funciona\b|"
                  r"\bdesconozco (si|su) (funciona|funcionamiento|estado)\b|\bno (lo |la )?puedo probar\b|\bsin testear\b|"
                  r"\bno testead[oa]\b|\bse vende como esta\b|\bsin comprobar\b",
    "averia": r"\b(face ?id|touch ?id|camara|altavoz|microfono|wifi|bluetooth|lector|puerto( de carga)?|boton\w*|sonido|audio|"
              r"tactil|carga|vibracion|gatillo\w*|joystick|stick)\b[^.;\n]{0,30}\bno (funciona|va|lee|responde|carga)\w*\b|"
              r"\bno (lee|reconoce) (los )?(discos|juegos|cartuchos|sim)\b|\bsin face( ?id)?\b|\bpantalla (levantada|despegada|separada|abombada)\b|\bbateria hinchada\b|"
              r"\bno carga\b|\bno funciona\b|\bdefectuos[oa]\b|\bse apaga sol[oa]\b|\bse reinicia\b|\bsobrecalienta\b|"
              r"\bfunciona (todo )?(bien|perfectamente|perfecto) (excepto|menos|salvo) (el|la|los|las)\b|" + _AVERIA_EXTRA + "|" +
              _AVERIA_OTRAS,
}
# Tiendas / compraventas que publican como particulares: precio de tienda y otras reglas (auditoría 12/11:
# "Somos tiend[a]", "Ref. 263252 ... Estamos abiertos de lunes a viernes ... Majadahonda"). No son chollos de particular.
PROBLEMAS["tienda"] = (
    r"\bsomos (una )?tiend\w*|\bnuestra tienda\b|\bnuestros (productos|moviles|telefonos|equipos|dispositivos|clientes)\b|"
    r"\btodos nuestros\b|\btienda (fisica|de informatica|de telefonia|de moviles|de videojuegos|de reparacion\w*|online)\b|"
    r"\bestamos abiertos\b|\bhorario (de )?(apertura|tienda|comercial)\b|\bde lunes a (viernes|sabado)\b|"
    r"\b(no dudes en )?llamarnos\b|\bvisitanos\b|\bte esperamos en\b|\bnuestro (local|establecimiento|taller|servicio tecnico)\b|"
    r"\bcompra ?venta\b|\bcash converters\b|\binstant cash\b|\bhacemos envios\b|\bfactura con iva\b|\biva incluido\b|"
    r"^[^\n]*\n\W*ref\.? ?\d{4,}\b|"
    # 13/11: «Enviamos en 24 Horas ... ¡Producto probado y verificado por nosotros! ... nuestra página web ... consultar
    # por stock», «Más modelos en mi perfil»
    r"\benviamos\b|\bnuestra (pagina )?web\b|\bnuestras (ofertas|tiendas|redes)\b|\b(verificad[oa]|revisad[oa]|probad[oa]) "
    r"(y \w+ )?por nosotros\b|\bconsulta\w* (por |el |nuestro )?stock\b|\bagreganos\b|\banadenos\b|\bsiguenos\b|"
    r"\bmas (modelos|moviles|telefonos|iphones?|consolas|unidades|dispositivos) (disponibles )?(en|de) (mi|nuestro) (perfil|web)\b|"
    r"\btenemos (mas |otros |varios )?(modelos|unidades|stock)\b|\breacondicionad[oa]s? (por nosotros|profesional\w*)\b"
)
PROBLEMAS = {k: re.compile(v) for k, v in PROBLEMAS.items()}
# 13/11 (2.ª revisión): cristal trasero o delantero roto = algo roto («nada roto»), no solo grado D
PROBLEMAS["cristal_roto"] = re.compile(_TRASERA_ROTA.pattern + "|" + _DELANTERO_ROTO.pattern)


# Para «bloqueado» solo vale la negación pegada: la de una lista anterior no llega («sin caja sin cargador blocado»)
_NEGACION_INMEDIATA = re.compile(r"\b(no|ni|nunca|sin|jamas|libre de)\s+((esta|estan|es|son|ha estado|esta ni|viene)\s+)?$")


def problemas(texto: str, es_nuevo: bool) -> list[str]:
    out = []
    for nombre, pat in PROBLEMAS.items():
        for m in pat.finditer(texto):
            if m.group(0).startswith(("blocad", "bloquead")):
                if _NEGACION_INMEDIATA.search(texto[max(0, m.start() - 25):m.start()]):
                    continue                    # «no está bloqueado»; pero «sin caja sin cargador blocado» sí lo es
            elif negado(texto, m.start()):
                continue
            antes = texto[max(0, m.start() - 22): m.start()]
            if re.search(r"\bsi\s+(\w+\s+)?$|\bpor si\b|\bpreguntar si\b|\bni\b", antes):
                continue                                # "si no enciende te devuelvo..."
            if nombre == "pantalla_rota" and re.search(r"protector|cristal templado|funda|trasera", antes + m.group(0)):
                continue
            if nombre == "cristal_roto" and not _cristal_roto_valido(texto, m):
                continue
            if nombre == "pantalla_rota" and re.search(
                    r"^[^.;\n]{0,60}\b(es|era|son|esta en) (el |del |en el )?(cristal|vidrio|protector)\w*( templado)?\b|"
                    r"^[^.;\n]{0,60}\b(cristal|vidrio) templado\b", texto[m.end():m.end() + 80]):
                continue                                # «grietas en la pantalla pero es el cristal templado»
            if nombre == "sin_probar" and es_nuevo:
                continue                                # "precintado, sin probar" = sin usar
            if nombre == "averia" and re.match(r"(pantalla|display|lcd|panel|camara|zoom|lente|objetivo|estabilizador)\b",
                                               m.group(0)) and \
                    re.search(r"\b(sin|ni|no tiene|no hay|no presenta|no se (le )?ve|ningun\w*|nada de|cero)\b", m.group(0)):
                continue                                # "la pantalla no tiene manchas ni puntos muertos"
            if nombre == "averia" and re.search(r"\bfunciona\b", m.group(0)) and \
                    re.search(r"\b(no|nada) (funciona|va) mal\b", texto[max(0, m.start() - 5): m.end() + 5]):
                continue
            if nombre == "no_enciende" and m.group(0).startswith("muert") and not re.search(r"\b(movil|consola|placa|pantalla|esta|telefono)\s+$", antes):
                continue
            if nombre == "mojado" and m.group(0) == "humedad" and re.search(r"(resistente|resistencia|proteccion)", antes):
                continue
            out.append(nombre)
            break
    return out


# ───────────────────────── Extras ─────────────────────────
FRANQUICIAS = r"(mario|zelda|pokemon|fifa|fc ?2[4-7]|call of duty|cod|gta|spider-?man|god of war|minecraft|kirby|" \
              r"splatoon|smash|animal crossing|metroid|donkey kong|fortnite|astro bot|gran turismo|horizon|" \
              r"the last of us|uncharted|forza|halo|elden ring|resident evil)"
ACCESORIOS = {
    "funda": r"\bfundas?\b", "estuche": r"\bestuches?\b", "cargador": r"\bcargador\w*\b", "cable": r"\bcables?\b",
    "protector": r"\bprotector\w*\b|\bcristal templado\b", "dock": r"\bdock\b|\bbase (de carga|dock)\b",
    "auriculares": r"\bauriculares\b|\bcascos\b", "tarjeta_sd": r"\bmicro ?sd\b|\btarjeta( de memoria)? sd\b",
    "volante": r"\bvolantes?\b", "grips": r"\bgrips?\b|\bagarres?\b", "correas": r"\bcorreas?\b",
    "pencil": r"\bpencil\b|\blapiz\b", "teclado": r"\bteclado\b|\bmagic keyboard\b|\bsmart keyboard\b",
    "base_carga": r"\bbase de carga\b|\bestacion de carga\b|\bcargador de mandos\b", "camara": r"\bcamara ps5\b|\bhd camera\b",
}


def _contar(pat: str, texto: str) -> int | None:
    mejor = None
    for m in re.finditer(pat, texto):
        if negado(texto, m.start()):
            continue
        n = numero(m.group(1))
        if n is not None and 0 < n <= 12:
            mejor = max(mejor or 0, n)
    return mejor


def extras(titulo: str, texto: str, familia: str | None, garantia_flag: bool | None = None) -> dict:
    """`titulo` y `texto` (=título+descripción) ya limpios. `familia` del producto principal."""
    e: dict = {}
    if familia == "consola":
        # en la Switch los Joy-Con vienen de serie: "con mandos Joy-Con" no es un mando extra
        tx = re.sub(r"\b(\d+|dos|un|uno|sus|los|con|y|\+)?\s*mandos?\s+(nintendo\s+)?joycon\b", " joycon ", texto) \
            if hay(r"\bswitch", titulo) else texto
        n = _contar(rf"\b{NUM}\s*(mandos?|dualsense|controladores)\b", tx)
        if n is None and hay(r"\bswitch", titulo) and buscar_afirmado(r"\b(par de |pareja de |2 |dos )?joycon (extra|adicional\w*)\b", texto):
            n = 2
        if n is None and buscar_afirmado(r"\b(con|\+|y|incluye|incluido|mas)\s*(el |su |un |1 )?(mandos?|dualsense|dualshock\w*)\b|"
                                         r"\bmandos? (incluido|original)\b|\bmando pro\b", tx):
            n = 1
        if n is None and re.search(r"\bsin mandos?\b", texto):
            n = 0
        if n is not None:
            e["mandos"] = n
        j = _contar(rf"\b{NUM}\s*(juegos?|videojuegos?)\b", texto)
        if j is None and buscar_afirmado(rf"\b(con|\+|y|incluye|mas|regalo)\s*(el |un |1 )?(juegos?|videojuegos?)\b|\+\s*{FRANQUICIAS}\b|"
                                         r"\bjuegos? (incluido|de regalo)", texto):
            j = 1
        if j is None and re.search(r"\bsin juegos?\b", texto):
            j = 0
        if j is not None:
            e["juegos"] = j
    if familia in ("movil", "tablet", "consola"):
        b = re.search(r"\b(?:bateria|bat\.?|salud(?: de (?:la )?bateria)?|condicion de (?:la )?bateria)\s*(?:al|del|de|:|-|\s)*\s*(\d{2,3})\s*%", texto) \
            or re.search(r"\b(\d{2,3})\s*%\s*(?:de\s*)?(?:la\s*)?(?:bateria|bat\b|salud|de salud)", texto)
        if b and 40 <= int(b.group(1)) <= 100:
            e["bateria"] = int(b.group(1))
        c = re.search(r"\b(\d{1,4})\s*ciclos\b", texto)
        if c:
            e["ciclos"] = int(c.group(1))
        if buscar_afirmado(r"\bbateria (nueva|recien cambiada|cambiada|sustituida|reemplazada)\b", texto):
            e["bateria_cambiada"] = True
        if familia != "consola" and buscar_afirmado(r"\blibre\b|\bliberad[oa]\b|\bsin restriccion de operador\b", texto):
            e["libre"] = True
    if familia == "lego":
        if buscar_afirmado(r"\binstrucciones\b|\bmanual(es)?\b", texto):
            e["instrucciones"] = True
        elif re.search(r"\b(sin|ni) (las |el )?(instrucciones|manual)", texto):
            e["instrucciones"] = False
        if re.search(r"\bincomplet[oa]\b|\bfaltan? (algunas? |unas? |\d+ )?piezas?\b", texto) and \
                not re.search(r"\bno (le )?falta\w*\b", texto):
            e["completo"] = False
        elif buscar_afirmado(r"\bcomplet[oa]\b|\b100 ?% completo\b|\bno (le )?falta\w* (ninguna|nada)\b", texto):
            e["completo"] = True
        mf = _contar(rf"\b{NUM}\s*(minifiguras?|minifigs?|figuras?)\b", texto)
        if mf:
            e["minifiguras"] = mf
        if buscar_afirmado(r"\bmontad[oa]\b|\bexpuest[oa]\b", texto) and not re.search(r"\bsin montar\b", texto):
            e["montado"] = True
        elif re.search(r"\bsin montar\b|\bpiezas en (sus )?bolsas\b|\bbolsas sin abrir\b", texto):
            e["montado"] = False
    # Comunes
    m = buscar_afirmado(r"\bcaja\b", texto)
    if m and not re.search(r"\bcaja (de )?(carton|almacenaje|organizadora|fuerte)\b", texto[m.start(): m.start() + 25]):
        e["caja"] = True
    elif re.search(r"\bsin (la |su )?caja\b", texto):
        e["caja"] = False
    if buscar_afirmado(r"\bfactura\b|\bticket\b|\btique\w*\b|\bcomprobante de compra\b", texto):
        e["factura"] = True
    g = buscar_afirmado(r"\bgarantia\b", texto)
    if g or garantia_flag:
        e["garantia"] = True
        h = re.search(r"\bgarantia[^.\n]{0,30}?hasta\s+([a-z]+\s+(de\s+)?)?(20\d\d)", texto)
        if h:
            e["garantia_hasta"] = h.group(3)
    acc = [k for k, p in ACCESORIOS.items() if familia not in (None, "lego") and buscar_afirmado(p, texto)]
    if acc:
        e["accesorios"] = acc
    return e


# ───────────────────────── Arreglos ─────────────────────────

def arreglos_aplicables(texto: str, nicho: str | None, arreglos: list[dict]) -> list[str]:
    """ids de `arreglos` (activos, del nicho) cuyo `detecta` aparece afirmado en el texto."""
    out = []
    for a in arreglos:
        if not a.get("activo", True):
            continue
        if nicho and a.get("nichos") and nicho not in a["nichos"]:
            continue
        for palabra in a.get("detecta") or []:
            pat = re.compile(r"(?<![a-z0-9])" + re.escape(palabra.lower()) + r"(?![a-z0-9])")
            ok = False
            for m in pat.finditer(texto):
                if negado(texto, m.start()):
                    continue
                antes = texto[max(0, m.start() - 8): m.start()]
                if re.search(r"anti-?\s*$|\btmr\s*$", antes) or \
                        re.match(r"^\W{0,3}(\w+\W+){0,2}(anti-?\s*drift|tmr|hall|efecto hall|nuevos?|cambiados?)\b", texto[m.end(): m.end() + 30]):
                    continue
                if _POSITIVO_TRAS.match(texto[m.end(): m.end() + 40]) and not re.search(r"\bdrift\b|\bno\b", texto[m.end(): m.end() + 30]):
                    continue                    # "joysticks en perfecto estado"
                ok = True
                break
            if ok:
                out.append(a["id"])
                break
    return out


# ───────────────────────── Red de seguridad (13/11, 2.ª revisión) ─────────────────────────
# Palabras de riesgo que, si nada las resuelve (negación, accesorio, frase condicional), impiden que la
# oportunidad sea «fiable»: Pau tiene que leer la descripción. No descarta ni cambia el grado; la usa
# oportunidades (bandera «revisar_descripcion», riesgo medio, fuera de fiables=true).
# Cada patrón marca con el grupo «k» la palabra que hay que mirar si va negada («pantalla sin golpes»).
_RIESGO_PIEZA = r"(pantalla|pantallas|bateria|baterias|camara|camaras|carcasa|tapa trasera|trasera|chasis|cristal trasero|" \
                r"lcd|display|modulo|placa|face ?id|touch ?id|altavoz|puerto de carga|joysticks?|sticks?|lector|ventilador)"
_RIESGOS = [
    ("roto", r"\b(?P<k>rot[oa]s?|roturas?|rompi\w*|rajad[oa]s?|rajas?|grietas?|agrietad\w*|fisura\w*|"
             r"quebrad\w*|astillad\w*|crack\w*|rott[oa]|incrinat\w*|rachad\w*|reventad\w*)\b"),
    ("falla", r"\b(?P<k>falla\w*|fallo|fallos|falle|fallen|fallando|guast\w*)\b"),
    ("no_va", r"\b(?P<k>no (va|van|anda|andan|tira|tiran|rula|rulan|furula|furulan|chuta|chutan))\b"
              r"(?! (a|al|incluid\w*|con|en|mal|lent\w*|nada|tan|muy|rapid\w*|como|de|el|la|los|las|y|sin)\b)"),
    ("no_funciona", r"\b(?P<k>no (funciona|funcionan|funcione|funcionaba|responde|responden|enciende|encienden|carga|cargan|"
                    r"conecta|conectan|detecta|reconoce|suena|vibra|lee (los |el )?(discos?|juegos?|cartuchos?|sim|tarjeta)))\b"
                    r"(?! (a |al |mal|nada mal|ofertas|mensajes)\b)"),
    ("reparado", r"\b(?P<k>reparad\w*|reparar\w*|reparacion(?!\w* en caso)\w*|reparo|arreglad\w*|arreglar(?!\w* (el |de |en )?precio)\w*|"
                 r"riparat\w*|riparazion\w*|repair\w*|reparacao)\b"),
    ("pieza_cambiada", rf"\b{_RIESGO_PIEZA}\b[^.;\n]{{0,30}}\b(?P<k>cambiad\w*|sustituid\w*|reemplazad\w*|repuesto|"
                       r"no (es |son )?(la |el )?original\w*|compatibles?|generic\w*|desconocid\w*|no genuin\w*|de otra marca)|"
                       rf"\b(?P<k2>cambiad[oa]s?|cambio de|cambiar|cambiarle|cambie|cambiamos|sustitu\w*|reemplaz\w*)\b"
                       rf"[^.;\n]{{0,20}}\b{_RIESGO_PIEZA}\b"),
    ("bateria", r"\bbateria\b[^.;\n]{0,25}\b(?P<k>mal|mala|regular|baja|hinchad\w*|degradad\w*|floja|gastad\w*|"
                r"dura poco|no dura|no aguanta|se descarga|desconocid\w*|cambiarla|cambiar|tocad\w*|justa|aviso)\b"),
    ("pantalla", r"\bpantalla\b[^.;\n]{0,25}\b(?P<k>golpe\w*|tocad\w*|defect\w*|problem\w*|manch\w*|lineas?|puntos? (negro|blanco|"
                 r"muerto|de luz)\w*|sombra\w*|quemad\w*|parpade\w*|despegad\w*|levantad\w*|abombad\w*|pixel\w*|burn\w*|"
                 r"no (va|funciona|responde)\w*)\b"),
    ("bloqueo", r"\b(?P<k>bloquead\w*|bloqueo|blocad\w*|bloccat\w*|locked|icloud|apple ?id|frp|mdm|"
                r"cuenta (de )?(icloud|apple|google|samsung|xiaomi|huawei)|cuenta (vinculad|asociad|activ|iniciad|puesta)\w*)\b"
                r"(?!\s*(directo|inmediato|automatico|desvinculad\w*|borrad\w*|eliminad\w*|quitad\w*|fuera|cerrad\w*|libre|"
                r"limpi\w*|desactivad\w*|cerrad\w*|(de |a |las |mis )?(ofertas|mensajes|usuarios|chats?))\b)"),
    ("piezas", r"\b(?P<k>(solo|para) (piezas|despiece|repuestos?|recambios?))\b"),
    ("duda", r"\b(?P<k>no (se|sabria decir|sabemos|lo se|estoy segur[oa]) si (va|van|funciona\w*|anda\w*|esta bien|carga\w*|"
             r"lee\w*)|no (lo |la |los |las )?(he |hemos )?(podido )?(probar|comprobar|probado|comprobado))\b"),
    ("intermitente", r"\b(?P<k>a ratos|intermiten\w*|de vez en cuando|a ?veces (se|no|falla\w*|hace|da|tarda|"
                     r"pierde|desconecta|va|reinicia|apaga|cuelga|congela))\b"),
    ("defecto", r"\b(?P<k>defect\w*|averi\w*|estropead\w*|danad\w*|desperfecto\w*|taras?|problem(a|as|illa)|"
                r"(da|dio|sale|salta|aparece|muestra|tiene|con) (un |el |algun )?(error|errores|aviso))\b"
                r"(?! (de|con) (los |el |la )?(espacio|tiempo|dinero|salud|trabajo|mudanza|envios?|paqueteria|compradores?)\b)"),
    ("caida", r"\b(?P<k>se (me |le |nos )?(cayo|callo|ha caido|cayeron)|caida|caidas)\b"),
    ("manipulado", r"\b(?P<k>manipulad\w*|soldadura|resoldad\w*|reball\w*|modificad\w*|flashead\w*|jailbreak|hackead\w*|"
                   r"chipead\w*|banead\w*|baneo|(abiert[oa]|se abrio|abri) (para|por) (limpiar\w*|cambiar\w*|reparar\w*|arreglar\w*|revisar\w*|"
                   r"solucionar\w*|un tecnico|el tecnico|tecnico|servicio))\b"),
    ("mojado", r"\b(?P<k>mojad\w*|se (me |le )?(cayo|callo) al agua|oxidad\w*|(?<!metal )liquidos?|humedad)\b"),
]
_RIESGOS = [(n, re.compile(p)) for n, p in _RIESGOS]
_RIESGO_ACCESORIO = re.compile(r"\b(protector\w*|cristal templado|templad\w*|funda|fundas|caja|estuche|embalaje|blister|"
                               r"carcasa protectora|mica|cable|cargador|correa|bolsa|manual|precinto|plastico)\b[^.;\n]{0,25}$")
_RIESGO_CONDICIONAL = re.compile(r"(\bsi\s+(\w+\s+){0,2}$|\bpor si\b|\ben caso de\b|\bcualquier\b|\bevitar\b|\bpreguntar si\b|"
                                 r"\bpregunta\w* si\b|\bsupuest\w*|\bhabra\b|\bpuede(s|n)? (haber|tener)\b|\bdevuelv\w*\b)[^.;\n]{0,25}$")
_NEG_EXTRA = re.compile(r"\b(nada|0|cero|nunca|jamas|ningun\w*)\s+((esta|estan|ha estado|se ha|ha sido|tiene)\s+)?$")
_RIESGO_POSITIVO = re.compile(r"\b(resistente|resistencia|proteccion|protegid\w*|anti\w*)\b[^.;\n]{0,15}$|"
                              r"\b(seguro|garantia|cobertura|cubre|plan renove)\b[^.;\n]{0,25}$")
# Lo roto/dañado es el protector, la funda o la caja: «lo que se ve roto es el cristal protector»
_RIESGO_ES_ACCESORIO = re.compile(r"^[^.;\n]{0,40}\b(es|era|son) (el |la |del |de la )?(cristal (protector|templado)|protector\w*|"
                                  r"templado|funda|caja|embalaje|mica)\b")


def riesgos_sin_resolver(texto: str) -> list[str]:
    """Palabras de riesgo de `texto` (ya limpio) que ninguna regla resuelve: ni van negadas («sin roturas»,
    «nunca reparado», «no tocada»), ni hablan de un accesorio («la caja tiene un golpe»), ni son condicionales
    («si tienes cualquier problema…»). Lista de nombres de riesgo (vacía = nada que revisar)."""
    out = []
    for nombre, pat in _RIESGOS:
        for m in pat.finditer(texto):
            g = "k" if m.group("k") is not None else ("k2" if "k2" in pat.groupindex else "k")
            k = m.start(g) if m.group(g) is not None else m.start()
            if nombre == "bloqueo" and m.group("k").startswith(("blocad", "bloquead")):
                if _NEGACION_INMEDIATA.search(texto[max(0, k - 25):k]):
                    continue
            elif negado(texto, k, 30) or negado(texto, m.start(), 30) or _NEG_EXTRA.search(texto[max(0, k - 30):k]):
                continue                        # «sin roturas», «nunca reparado», «nada roto», «0 problemas»
            antes = texto[max(0, m.start() - 40):m.start()]
            if (nombre != "bloqueo" and _RIESGO_ACCESORIO.search(antes)) or _RIESGO_CONDICIONAL.search(antes) or \
                    _RIESGO_POSITIVO.search(antes):
                continue
            if nombre in ("roto", "defecto") and _RIESGO_ES_ACCESORIO.search(texto[m.end():m.end() + 60]):
                continue
            if nombre == "bloqueo" and re.search(r"\b(desvinculad\w*|desbloquead\w*|desactivad\w*|fuera|salid\w*|cerrad\w*|"
                                                 r"borrad\w*|eliminad\w*|quitad\w*|libre)\s+(de\s+)?(la |su |mi )?(cuenta (de )?)?$",
                                                 texto[max(0, k - 40):k]):
                continue                        # «desvinculado de iCloud», «libre de cuenta Google»
            if nombre == "bloqueo" and re.search(r"(ofertas?|mensajes?|=|absurd\w*|tonteri\w*|regate\w*)[^.;\n]{0,25}$", antes):
                continue                        # «ofertas absurdas = bloqueo directo»
            if nombre == "pieza_cambiada":
                ini = max(texto.rfind(".", 0, m.start()), texto.rfind("\n", 0, m.start())) + 1
                fin = min([x for x in (texto.find(".", m.end()), texto.find("\n", m.end())) if x >= 0] or [len(texto)])
                if _ORIGINAL_FUERTE.search(texto[ini:fin]) and not _NO_ORIGINAL.search(texto[ini:fin]):
                    continue                    # «batería cambiada en el servicio oficial de Apple»
            if nombre == "reparado" and re.search(r"\b(garantia|servicio tecnico|taller)\b", antes[-20:]) and \
                    not re.search(r"\b(ha sido|fue|esta|estuvo|lo he|la he|se ha)\b", antes):
                continue                        # «garantía de reparación», «servicio técnico de reparación»
            out.append(nombre)
            break
    return out
