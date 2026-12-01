"""Lee el mensaje de un comprador con reglas (sin IA).

`leer(texto, precio_publicado, precio_actual)` devuelve:
    {"intencion": "insulto"|"spam"|"seguridad"|"oferta"|"acepta"|"regateo"|"rechaza"|"compra_hecha"
                  |"preguntas"|"saludo"|"gracias"|"desconocido",
     "cifra": float|None,            # cifra que ofrece
     "temas": [..],                  # preguntas que sabemos contestar, en orden de aparición
     "senales": [..]}                # lo que ha casado, para depurar

Temas: disponible, envio, recogida, incluye, funciona, estado, bateria, factura, garantia, fotos, precio
(«¿precio final?» sin cifra = regateo), pago (cómo se paga), libre (operador), completo (Lego), motivo (por qué lo vendes).

Prioridad fija: insulto/spam > seguridad (pago o contacto fuera de Wallapop, datos personales) > lo demás.
Reutiliza el lector del negociador (normalizar, patrones de pago fuera, cifras).
"""
import re

from ..negociador import lector as lector_neg

normalizar = lector_neg.normalizar

_INSULTO = [r"\bgilipollas\b", r"\bidiota\b", r"\bimbecil\b", r"\bsubnormal\b", r"\bcabron\w*\b",
            r"\bhijo de (puta|perra)\b", r"\bhdp\b", r"\b(eres|sois|vaya) (un |una |unos )?(put[oa]s?|mierda)\b",
            r"\bvete a la mierda\b", r"\bpayas[oa]\b",
            r"\bcapull[oa]\b", r"\bmamon\b", r"\bretrasad[oa]\b", r"\bque te (jodan|den)\b", r"\bjodete\b",
            r"\b(eres|sois|vaya|menudo|menuda) (un |una |unos )?(ladron|ladrones|estafador\w*)\b", r"\bsinverguenza\b", r"\bpringad[oa]\b", r"\bgilipuertas\b",
            r"\btont[oa] del culo\b", r"\bcomemierda\b", r"\bzorr[oa]\b", r"\bmaricon\b", r"\bpaleto\b"]
_SPAM = [r"\bgana(r)? dinero\b", r"\bcripto\w*\b", r"\bbitcoin\b", r"\binversion(es)? (segura|garantizada)\b",
         r"\bsiguem?e en\b", r"\bvisita mi perfil\b", r"\bcompro (todo|cualquier) (tipo|cosa)\b",
         r"\bprestamos?\b", r"\btrabajo desde casa\b", r"\bganancias?\b.*\bdiari", r"\bonlyfans\b",
         r"\bcasino\b", r"\bapuestas?\b"]
# Además de lo del negociador (Bizum, WhatsApp, teléfonos, enlaces, correos...):
_SEGURIDAD = [r"\b(tu|su) (numero|telefono|movil|tlf|whats?app|correo|email|mail|dni|nie|direccion exacta)\b",
              r"\bpasame (tu|el) (numero|telefono|movil|contacto|correo|email)\b", r"\bdame (tu|el) (numero|contacto)\b",
              r"\bnumero de (telefono|movil|cuenta|tarjeta)\b", r"\b(mi|un) mensajero\b", r"\bmi transportista\b",
              r"\bmando (a )?(un|mi) (mensajero|repartidor)\b", r"\b(dhl|ups|fedex|mrw|seur|nacex|gls)\b",
              r"\b(envio|transporte) (por mi cuenta|privado|por fuera)\b", r"\bcodigo (que|de) (te|confirmacion|verificacion)\b",
              r"\bte (paso|mando|envio) (un )?(enlace|link|codigo)\b", r"\bdatos (personales|bancarios)\b",
              r"\b(efectivo|en metalico|cash)\b", r"\bpago en mano\b", r"\bte pago (en mano|al recoger|cuando lo recoja)\b",
              r"\bverific(a|ar) (tu|la) (cuenta|identidad)\b", r"\b(nombre|apellidos) completos?\b",
              r"\bwallapop (pay|protect)? ?(me|te) (ha|han) (enviado|mandado)\b", r"\bformulario\b"]

_TEMAS = {
    "disponible": r"\b(sigue|esta|aun|todavia|lo tienes|la tienes|lo sigues|sigues teniendo)\b.{0,25}\b(disponible|en venta|a la venta|vendiendo|teniendo)\b|"
                  r"\bdisponible\b|\b(lo|la) (sigues|tienes) (aun|todavia)\b|\besta vendid[oa]\b|\bse vendio\b|\bsigue\?",
    "envio": r"\benvi(o|os|as|arias|ar|amos|a)\b|\bmand(as|arias|arlo|arla)\b|\bcorreos\b|\bmensajer\w*\b|\bshipping\b|"
             r"\bpunto de (recogida|entrega)\b|\ba (domicilio|casa)\b|\bpor wallapop\b|\bcuanto tarda\b|\bdesde donde\b",
    "recogida": r"\brecog(er|erlo|erla|ida|o)\b|\ben mano\b|\bquedar\b|\bquedamos\b|\ben persona\b|\bpasar(me)? a\b|"
                r"\bpor donde (estas|vives|eres)\b|\bde donde eres\b|\bdonde (estas|vives|lo tienes|se recoge)\b|"
                r"\bzona\b|\bdireccion\b|\bcerca de\b|\bir a por\b|\bvenir a por\b",
    "incluye": r"\bincluy\w*\b|\bque (lleva|trae|viene)\b|\bviene con\b|\blleva (caja|cargador|cable|mandos?|juegos?|funda)\b|"
               r"\bcon (caja|cargador|cable|mandos?|juegos?|funda)\b|\btrae\b|\bcaja\b|\bcargador\b|\bmandos?\b|"
               r"\bjuegos?\b|\baccesorios\b|\bque viene\b|\btodo lo de la foto\b|\bcables?\b|\bminifig\w*\b|\binstrucciones\b",
    "funciona": r"\bfunciona\w*\b|\bva bien\b|\bfallo\w*\b|\bproblema\w*\b|\bdefecto\w*\b|\bdrift\b|\bruido\w*\b|"
                r"\baveria\w*\b|\bse calienta\b|\bprobad[oa]\b|\bperfecto estado\b|\bda imagen\b|\benciende\b",
    "estado": r"\bestado\b|\brayad\w*\b|\baranaz\w*\b|\brayas?\b|\bgolpes?\b|\bmarcas?\b|\bdesgaste\b|\bcomo nuev[oa]\b|"
              r"\bpantalla\b|\bdetalles?\b|\bcuidad[oa]\b|\buso\b|\banos tiene\b|\bantiguedad\b",
    "bateria": r"\bbateri\w*\b|\bsalud\b|\bciclos\b|\bautonomia\b|\bdura la carga\b",
    "factura": r"\bfactura\b|\bticket\b|\btique\w*\b|\bcomprobante\b|\bfacturas\b",
    "garantia": r"\bgarantia\b|\bdevolucion\w*\b|\bdevolver\b|\bproteccion\b",
    "fotos": r"\bfotos?\b|\bfotografias?\b|\bvideo\b|\bfoto (de|del)\b|\bensenar\w*\b|\bmas fotos\b",
    "precio": r"\bprecio (final|minimo|ultimo|fijo|negociable)\b|\bnegociable\b|\bultimo precio\b|\bminimo\b|\brebaj\w*\b|"
              r"\bdescuento\b|\bbaj(as|arias|ar|amelo|arlo|armelo)\b|\b(algo|un poco) menos\b|\bmejor precio\b|"
              r"\bdejar(lo|la|melo|mela)? (en|mas barato)\b|\b(muy|un poco|algo|bastante) caro\b|\bes (mucho|caro)\b|"
              r"\bcuanto (es lo menos|lo dejas|me lo dejas|seria lo minimo|pides)\b|\bajustar\b|\bmargen\b|\bprecio\?",
    "pago": r"\bcomo (se |te |lo )?(paga|pago|pagaria|hago el pago)\b|\bforma de pago\b|\bmetodo de pago\b|\bcomo lo compro\b",
    "libre": r"\blibre\b|\bliberad[oa]\b|\boperador\b|\bcompania\b",
    "completo": r"\bcomplet[oa]\b|\bfalta (alguna|alguna pieza|algo|nada)\b|\bfaltan\b|\bpiezas\b",
    "motivo": r"\bpor ?que (lo|la) vendes\b|\bmotivo de (la )?venta\b|\bpor que se vende\b",
}
_TEMAS = {k: re.compile(v) for k, v in _TEMAS.items()}

_OFERTA_PISTAS = [r"\bte (doy|ofrezco|pago|propongo)\b", r"\b(doy|ofrezco|pago)\b", r"\bdejas en\b", r"\bdejarias en\b",
                  r"\bme lo dejas\b", r"\bme la dejas\b", r"\b(lo|la) dejas\b", r"\bpor\s+\d", r"\ben\s+\d",
                  r"\b\d+\s*(€|e|eur|euros|pavos|napos|eurillos)\b", r"\bque tal\b", r"\bpodria(s)?\b", r"\bacepta(s|rias)\b",
                  r"\bvale\b", r"\bseria\b", r"\bhasta\b", r"\bmaximo\b", r"\bpuedo\b", r"\btengo\b", r"\bllego\b",
                  r"\bsi me (lo|la) dejas\b", r"\b\d+\s*\?"]
_ACEPTA = [r"^(ok|okey|vale|venga|dale|hecho|trato|perfecto|genial|de acuerdo|acepto|si|sip|claro|va|bueno vale|ok vale|guay|bien)\b",
           r"\btrato hecho\b", r"\bacepto\b", r"\bme (lo|la) quedo\b", r"\blo compro\b", r"\bla compro\b",
           r"\bme vale\b", r"\bme parece bien\b", r"\bcerramos\b", r"\bpues (lo|la) compro\b", r"\bme encaja\b",
           r"\b(hago|te hago) la (compra|oferta|reserva)\b", r"\bme sirve\b", r"\blo reservo\b", r"\bme lo llevo\b"]
_RECHAZA = [r"^no\b", r"\bno gracias\b", r"\bno,? gracias\b", r"^paso\b", r"\bno me interesa\b", r"\bdemasiado\b",
            r"\bya he encontrado\b", r"\bya (lo|la) he comprado (a|en) otr\w*\b", r"\bmuy caro\b", r"\bnada\b", r"\bolvidal[oa]\b",
            r"\bno me (sale|compensa|llega)\b", r"\bno puedo\b"]
# Aceptación clara (compra) frente a un «vale/ok» que puede ser solo acuse de recibo
_ACEPTA_FUERTE = [r"\btrato\b", r"\bacepto\b", r"\bme (lo|la) quedo\b", r"\b(lo|la) compro\b", r"\bcerramos\b",
                  r"\b(hago|te hago) la (compra|oferta|reserva)\b", r"\blo reservo\b", r"\bme (lo|la) llevo\b",
                  r"\bme (vale|sirve|encaja|parece bien)\b", r"\bhecho\b", r"\bdale\b", r"\bvenga\b"]
_COMPRA_HECHA = [r"\bya (lo|la|te lo|te la) he (comprado|pagado|reservado)\b", r"\bya (esta|te he hecho la) (compra|pago|oferta)\b",
                 r"\bte (he hecho|acabo de hacer|hice) la (compra|oferta)\b", r"\bya (he|lo he) pagado\b", r"\bcompra hecha\b",
                 r"\bya te (la|lo) he comprado\b"]
_SALUDO = r"^(hola|buenas|buenos dias|buenas tardes|buenas noches|hey|ey|holi|hello|hi|que tal)[\s!.,:)]*(que tal|como estas|como va)?[\s!.,?:)]*$"
_GRACIAS = r"^(muchas )?(gracias|grcs|thx|ok gracias|vale gracias|perfecto gracias|genial gracias|mil gracias|de nada|ok|vale|perfecto|genial|entendido)[\s!.,:)]*$"


def _casa(patrones, t) -> list[str]:
    return [p for p in patrones if re.search(p, t)]


def cifras(t: str, precio_publicado: float | None) -> list[float]:
    """Cifras que pueden ser una oferta: como las del negociador, pero admitiendo ofertas muy bajas
    (una «ridícula» también es oferta) y nunca por encima del doble de lo publicado."""
    salida = []
    for v in lector_neg.cifras_precio(t, None):
        if precio_publicado and not (0.05 * float(precio_publicado) <= v <= 2 * float(precio_publicado)):
            continue
        salida.append(v)
    return salida


def temas(t: str) -> list[str]:
    encontrados = []
    for clave, pat in _TEMAS.items():
        m = pat.search(t)
        if m:
            encontrados.append((m.start(), clave))
    return [k for _, k in sorted(encontrados)]


def leer(texto: str, precio_publicado: float | None = None, precio_actual: float | None = None) -> dict:
    t = normalizar(texto)
    r = {"intencion": "desconocido", "cifra": None, "temas": [], "senales": []}
    if not t:
        return r

    s = _casa(_INSULTO, t)
    if s:
        return {**r, "intencion": "insulto", "senales": s}
    s = _casa(_SPAM, t)
    if s:
        return {**r, "intencion": "spam", "senales": s}
    if lector_neg.leer(texto)["intencion"] == "pago_fuera":
        return {**r, "intencion": "seguridad", "senales": lector_neg.leer(texto)["senales"]}
    s = _casa(_SEGURIDAD, t)
    if s:
        return {**r, "intencion": "seguridad", "senales": s}

    s = _casa(_COMPRA_HECHA, t)
    if s:
        return {**r, "intencion": "compra_hecha", "senales": s}

    ts = temas(t)
    nums = cifras(t, precio_publicado)
    pistas = _casa(_OFERTA_PISTAS, t)
    if nums and (pistas or len(t) < 25):
        cifra = nums[-1]
        if precio_actual is not None and abs(cifra - float(precio_actual)) < 0.5:
            return {**r, "intencion": "acepta", "cifra": cifra, "temas": [x for x in ts if x != "precio"],
                    "senales": ["cifra=contraoferta"], "fuerte": True}
        return {**r, "intencion": "oferta", "cifra": cifra, "temas": [x for x in ts if x != "precio"],
                "senales": pistas or ["cifra"]}

    pregunta = "?" in texto
    acepta = _casa(_ACEPTA, t)
    if acepta and not pregunta and "precio" not in ts and not re.match(r"^(si|vale|ok)\b.*\bpero\b", t):
        return {**r, "intencion": "acepta", "temas": ts, "senales": acepta, "fuerte": bool(_casa(_ACEPTA_FUERTE, t))}
    rechaza = _casa(_RECHAZA, t)
    if rechaza and not pregunta and not ts:
        return {**r, "intencion": "rechaza", "senales": rechaza}
    if "precio" in ts:
        return {**r, "intencion": "regateo", "temas": [x for x in ts if x != "precio"], "senales": ["precio"]}
    if ts:
        return {**r, "intencion": "preguntas", "temas": ts, "senales": ts}
    if re.match(_SALUDO, t):
        return {**r, "intencion": "saludo", "senales": ["saludo"]}
    if re.match(_GRACIAS, t):
        return {**r, "intencion": "gracias", "senales": ["gracias"]}
    if re.match(r"^(hola|buenas|hey)\b.{0,20}(me interesa|interesad[oa])", t) or re.search(r"\bme interesa\b", t):
        return {**r, "intencion": "preguntas", "temas": ["disponible"], "senales": ["interes"]}
    return r
