"""Cálculo puro de oportunidades (sin base de datos): costes de cada vía, banderas, riesgo,
nota, apertura/máximo y distancia. Todo lo que depende de la base vive en `puntuar.py`.

Desglose de una vía (ver CONTRATO.md):
    beneficio = precio_venta − compra − envio_compra − envio_venta − comision − material
                − pieza − coste_horas − riesgo − iva_rebu − perdidas
    iva_rebu  = 21/121 × max(0, precio_venta − compra)          (si ajustes.iva_rebu)
    perdidas  = perdidas_pct × max(0, precio_venta − compra)
    riesgo B  = (1 − exito) × max(0, compra + pieza − valor_recuperable_sin_arreglar)
    rentabilidad = beneficio / (compra + envio_compra + pieza + material)
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import datetime, timezone

from ..mercado import tiempos as _tiempos
from ..normalizar import estado as _estado
from ..normalizar.texto import limpiar as _limpiar_norm

ORDEN_GRADO = {"A": 0, "B": 1, "C": 2, "D": 3}

# Problemas que excluyen siempre (regla fija del contrato: nada muy roto)
PROBLEMAS_EXCLUIDOS = {
    "no_enciende", "para_piezas", "piezas", "pantalla_rota", "pantalla_rajada", "icloud",
    "cuenta_bloqueada", "bloqueado", "bloqueo_cuenta", "mojado", "sin_probar", "soldar", "placa_rota",
    "precio_incoherente",  # p. ej. consola a 1 €: casi seguro no es el producto (lo marca normalizar)
    "averia",  # algo concreto no funciona (Face ID, micro, puerto…): regla «nada roto»
    "tienda",  # tienda/compraventa que publica como particular (auditoría 12/11): no es un chollo de particular
    "no_es_producto", "fuera_de_espana",   # por si llegan con ficha (el motor ya los descarta)
    "estafa",  # lo marca Pau (correcciones) o se aprende de anuncios casi iguales
    "cristal_roto",  # 13/11: cristal trasero/delantero roto («nada roto»)
}
# Problemas de normalizar que no excluyen pero hacen que la oportunidad NO sea fiable (bandera con el mismo nombre)
PROBLEMAS_NO_FIABLES = ("modelo_dudoso", "incompleto")
# Lo mismo en el texto (por si normalizar no lo ha marcado). Se ignora si va negado («no está mojado»).
_PATRONES_EXCLUIDOS = [
    ("no_enciende", r"\bno (?:enciende|arranca|funciona|da imagen|carga)"),
    ("para_piezas", r"para (?:piezas|despiece|reparar)|despiece"),
    ("pantalla_rota", r"pantalla (?:rota|rajada|partida|agrietada)|cristal roto"),
    ("icloud", r"icloud|bloqueado por cuenta|cuenta bloqueada|bloqueo de activacion|bloqueado a operador"),
    ("mojado", r"mojad[oa]|se (?:le )?(?:cayo|mojo) (?:al|en el) agua|dano por (?:agua|liquido)"),
    ("sin_probar", r"sin probar|\bno (?:lo |la )?(?:he )?(?:podido )?probad[oa]|no se si funciona"),
]
_NEGACION = re.compile(r"(?:\bno\b|\bni\b|\bsin\b|\bnunca\b|\bnada\b)[\w ]{0,12}$")

_PAGO_FUERA = re.compile(
    r"bizum|transferencia|whats ?app|wasap|watsap|paypal (?:amigos|familia|friends)|"
    r"\b[6789]\d{2}[ .]?\d{3}[ .]?\d{3}\b|telegram|solo efectivo por adelantado|western union")
# Envío fuera de la protección de Wallapop o pago por adelantado: el timo típico (auditoría 12/11, PS5 Pro
# «‼️ Envíos solamente por INPOST» de una cuenta recién creada)
_ENVIO_FUERA = re.compile(
    r"\bfuera de wallapop\b|\bsin (usar )?wallapop\b|\bno (uso|utilizo|hago|acepto) (el |los )?(envios? (de|por|con) )?wallapop\b|"
    r"\benvio (por mi cuenta|aparte|particular|por fuera)\b|\bpor fuera de (la )?(app|aplicacion|plataforma)\b|"
    r"\b(solo|solamente|unicamente|exclusivamente)\b[^.\n]{0,20}\b(inpost|mrw|seur|ups|dhl|gls|nacex|correos express|ctt|zeleris|tipsa)\b|"
    r"\benvios?\b[^.\n]{0,15}\b(solo|solamente|unicamente|exclusivamente) (por|con|mediante) "
    r"(inpost|mrw|seur|ups|dhl|gls|nacex|correos|ctt)\b|\bpago (por )?adelantado\b|\bpaga(s)? (antes|primero)\b")
_SOLO_ENVIO = re.compile(r"\b(solo|solamente|unicamente|exclusivamente) (hago |por |mediante |con )?envios?\b|"
                         r"\bno (hago|hacemos|realizo) (la )?entregas? en mano\b|\bsin entrega en mano\b|"
                         r"\bno (entrego|quedo|quedamos) en (mano|persona)\b")
_DEFECTO = re.compile(r"\b(?:rot[oa]s?|averiad[oa]|defectuos[oa]|estropead[oa]|no va|falla|fallo)\b")
_DUDA_FUNCIONA = re.compile(r"no tengo (?:cargador|cable) para probar|no se como esta|tal cual|"
                            r"vendo como esta|sin garantia de funcionamiento")


def sin_tildes(t: str | None) -> str:
    t = (t or "").lower()
    return "".join(ch for ch in unicodedata.normalize("NFD", t) if unicodedata.category(ch) != "Mn")


def problemas_en_texto(texto: str) -> list[str]:
    """Problemas excluyentes detectados en el texto, ignorando las frases negadas."""
    t = sin_tildes(texto)
    hallados = []
    for nombre, patron in _PATRONES_EXCLUIDOS:
        for m in re.finditer(patron, t):
            previo = t[max(0, m.start() - 16):m.start()]
            # «no enciende» empieza ya por «no»; para él solo cuenta una doble negación («no es que no enciende»)
            if nombre != "no_enciende" and _NEGACION.search(previo):
                continue
            if nombre == "no_enciende" and re.search(r"\b(?:que|si)\s*$", previo):
                continue   # «pregunta si no enciende...» / «revisa que no carga» → demasiado ambiguo, no descarta
            hallados.append(nombre)
            break
    return hallados


def problema_excluyente(problemas: list[str] | None, texto: str) -> str | None:
    for p in problemas or []:
        if str(p).lower() in PROBLEMAS_EXCLUIDOS:
            return str(p).lower()
    en_texto = problemas_en_texto(texto)
    return en_texto[0] if en_texto else None


# ───────────── distancia ─────────────
def haversine_km(lat1, lon1, lat2, lon2) -> float | None:
    if None in (lat1, lon1, lat2, lon2):
        return None
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 1)


# ───────────── velocidad de venta ─────────────
def prob_vender(dias_mediana: float | None, dias: float = 14) -> float:
    """Prob. de vender en `dias` si la mitad se vende en `dias_mediana` (modelo exponencial:
    1 − 2^(−t/d)). Sin dato se asume 21 días (prudente)."""
    d = float(dias_mediana) if dias_mediana and dias_mediana > 0 else 21.0
    return round(1 - 2 ** (-dias / d), 3)


def prob_14d_de(ref: dict, precio_venta: float) -> tuple[float | None, float]:
    """(dias_venta, prob_14d) al precio de venta (ver tiempo_de)."""
    t = tiempo_de(ref, precio_venta)
    return t["dias"], t["prob_14d"]


def tiempo_de(ref: dict, precio_venta: float) -> dict:
    """Tiempo en venderse al precio de venta.
    Con `ref["tiempos"]` (parámetros de mercado.tiempos, análisis de supervivencia; lo añade puntuar._Cache):
    mediana de días o límite inferior honesto («más de X días»), prob. de vender en 14 días con intervalo y
    nº de eventos. Sin él (no hay modelo): método antiguo con la curva de mercado (punto con precio más cercano
    por arriba) o la mediana de días, marcado `metodo='curva'` y provisional."""
    if ref.get("tiempos"):
        return _tiempos.prever(ref["tiempos"], precio_venta)
    curva = [p for p in (ref.get("curva") or []) if isinstance(p, dict) and p.get("precio") is not None]
    if curva:
        curva.sort(key=lambda p: p["precio"])
        punto = next((p for p in curva if p["precio"] >= precio_venta), curva[-1])
        dias = punto.get("dias", ref.get("dias_mediana"))
        p14 = punto.get("p14")
        if p14 is None:
            p14 = prob_vender(dias)
        p14 = round(float(p14), 3)
    else:
        dias = ref.get("dias_mediana")
        p14 = prob_vender(dias)
    return {"dias": dias, "prob_14d": p14, "metodo": "curva", "provisional": True, "limite_inferior": False}


# ───────────── desglose de una vía ─────────────
# Fuera de la península (por el código postal español, 5 cifras): (prefijos, bandera)
ZONAS_FUERA_PENINSULA = {"canarias": ("35", "38"), "baleares": ("07",), "ceuta_melilla": ("51", "52")}
FACTOR_CARRETERA = 1.25      # km por carretera ≈ 1,25 × línea recta


def zona_de(cp: str | None) -> str | None:
    """'canarias' / 'baleares' / 'ceuta_melilla' o None (península o sin dato). Solo códigos postales españoles
    de 5 cifras: los portugueses ("3880-259") no son de Canarias (antes salían como fuera_peninsula)."""
    cp = str(cp or "").strip()
    if not re.fullmatch(r"\d{5}", cp):
        return None
    for zona, prefijos in ZONAS_FUERA_PENINSULA.items():
        if cp[:2] in prefijos:
            return zona
    return None


def coste_desplazamiento(dist_km: float | None, aj: dict) -> float:
    """Ir a recogerlo en coche (ida y vuelta por carretera): €/km + horas de viaje a `euro_hora`."""
    if not dist_km:
        return 0.0
    km = 2 * FACTOR_CARRETERA * float(dist_km)
    return round(km * float(aj.get("euro_km", 0.20)) + km / float(aj.get("velocidad_kmh", 80)) * float(aj["euro_hora"]), 2)


def desglose_via(*, precio_venta: float, compra: float, nicho: str | None, aj: dict, mano: bool,
                 ref: dict, arreglo: dict | None = None, valor_recuperable: float | None = None,
                 desplazamiento_km: float | None = None, zona: str | None = None) -> dict:
    """Desglose de una vía. `aj` = ajustes ya cargados (ver puntuar.cargar_ajustes).
    `desplazamiento_km`: el vendedor NO envía y está lejos ⇒ no hay envío de compra (no se puede comprar por
    envío), se cuenta ir a buscarlo (`desplazamiento`). `zona` ('canarias', 'baleares', 'ceuta_melilla'):
    envío más caro y, desde Canarias/Ceuta/Melilla, aduana (IVA de importación + gestión del DUA)."""
    nicho = nicho or ""
    sin_envio = desplazamiento_km is not None
    envio_compra = 0.0 if (mano or sin_envio) else float(aj["envio_medio"].get(nicho, 7))
    desplazamiento = coste_desplazamiento(desplazamiento_km, aj) if sin_envio and not mano else 0.0
    aduana = 0.0
    if zona and not mano and not sin_envio:
        envio_compra += float((aj.get("envio_extra_islas") or {}).get(zona, 15 if zona != "baleares" else 8))
        if zona in ("canarias", "ceuta_melilla"):
            ad = aj.get("aduana_islas") or {}
            aduana = round(float(ad.get("iva", 0.21)) * compra + float(ad.get("gestion", 15)), 2)
    proteccion = 0.0
    if not mano and not sin_envio:            # Protección Wallapop del comprador (solo compra con envío)
        proteccion = round(max(float(aj.get("proteccion_compra_min", 1.69)),
                               float(aj.get("proteccion_compra_pct", 0.08)) * compra), 2)
    envio_venta = float(aj["envio_venta_medio"].get(nicho, 0))
    comision = round(float(aj["comision_venta_pct"]) * precio_venta, 2)
    material = float(aj["material_medio"].get(nicho, 1.5))
    horas = float(aj["horas_base"].get(nicho, 0.5))
    pieza = riesgo = 0.0
    exito = None
    if arreglo:
        pieza = float(arreglo["coste_pieza"])
        horas += arreglo["minutos"] / 60
        exito = float(arreglo["exito"])
        recuperable = valor_recuperable if valor_recuperable is not None else 0.0
        riesgo = round((1 - exito) * max(0.0, compra + pieza - recuperable), 2)
    coste_horas = round(horas * float(aj["euro_hora"]), 2)
    margen = max(0.0, precio_venta - compra)
    iva = round(margen * 21 / 121, 2) if aj["iva_rebu"] else 0.0
    perdidas = round(float(aj["perdidas_pct"]) * margen, 2)
    beneficio = round(precio_venta - compra - envio_compra - proteccion - envio_venta - comision - material
                      - pieza - coste_horas - riesgo - iva - perdidas - desplazamiento - aduana, 2)
    inversion = compra + envio_compra + proteccion + pieza + material + desplazamiento + aduana
    tiempo = tiempo_de(ref, precio_venta)
    dias, p14 = tiempo["dias"], tiempo["prob_14d"]
    if exito is not None:
        p14 = round(p14 * exito, 3)   # si el arreglo sale mal no se vende al precio previsto
    d = {"precio_venta": round(precio_venta, 2), "compra": round(compra, 2), "envio_compra": envio_compra,
         "proteccion": proteccion, "coste_total": round(compra + envio_compra + proteccion + desplazamiento + aduana, 2),
         "envio_venta": envio_venta, "comision": comision, "material": material, "pieza": pieza,
         "horas": round(horas, 2), "coste_horas": coste_horas, "riesgo": riesgo, "iva_rebu": iva,
         "perdidas": perdidas, "beneficio": beneficio,
         "rentabilidad": round(beneficio / inversion, 3) if inversion > 0 else 0.0,
         "dias_venta": dias, "prob_14d": p14,
         "tiempo_venta": {k: v for k, v in tiempo.items() if k not in ("dias", "prob_14d")}}
    if desplazamiento or sin_envio:
        d["desplazamiento"] = desplazamiento
        d["desplazamiento_km"] = round(2 * FACTOR_CARRETERA * float(desplazamiento_km or 0), 1)
        d["sin_envio"] = True          # el vendedor no envía: hay que ir a buscarlo
    if aduana:
        d["aduana"] = aduana
    if zona:
        d["zona"] = zona
    if arreglo:
        d.update({"arreglo_id": arreglo["id"], "arreglo": arreglo.get("nombre"), "exito": exito,
                  "minutos": int(arreglo["minutos"]),
                  "se_hacer": bool(arreglo.get("se_hacer")),
                  "valor_recuperable": round(valor_recuperable or 0, 2)})
    return d


def costes_de(d: dict) -> float:
    """Columna `costes` de oportunidades: envíos + comisiones + material + pieza + horas + riesgo
    (+ IVA y pérdidas, que también salen del bolsillo)."""
    return round(sum(d.get(k, 0) for k in ("envio_compra", "proteccion", "envio_venta", "comision", "material", "pieza",
                                           "coste_horas", "riesgo", "iva_rebu", "perdidas", "desplazamiento",
                                           "aduana")), 2)


def maximo_compra(calcular, beneficio_min: float, rentabilidad_min: float, tope: float) -> float | None:
    """Precio de compra más alto que aún deja `beneficio_min` y `rentabilidad_min`.
    `calcular(compra) -> desglose`. El beneficio baja con la compra, así que basta bisección."""
    def vale(x):
        d = calcular(x)
        return d["beneficio"] >= beneficio_min and d["rentabilidad"] >= rentabilidad_min
    if not vale(0.0):
        return None
    lo, hi = 0.0, float(tope)
    if vale(hi):
        return float(math.floor(hi))
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if vale(mid) else (lo, mid)
    return float(math.floor(lo))


def _redondeo_oferta(x: float) -> float:
    if x >= 100:
        return float(math.floor(x / 5) * 5)
    if x >= 20:
        return float(math.floor(x))
    return round(x, 1)


def descuento_apertura(*, dias_publicado: float | None, bajadas: bool, favoritos: int | None,
                       conversaciones: int | None) -> float:
    """Descuento sobre lo pedido para la primera oferta (15-25 %).
    Base 18 %; +1 punto por semana publicado (máx. +4); +2 si ya ha bajado el precio;
    demanda alta (≥10 favoritos o ≥4 conversaciones) −3; sin interés tras una semana +1."""
    d = 0.18
    if dias_publicado:
        d += min(0.04, 0.01 * int(dias_publicado // 7))
    if bajadas:
        d += 0.02
    fav, conv = favoritos or 0, conversaciones or 0
    if fav >= 10 or conv >= 4:
        d -= 0.03
    elif (dias_publicado or 0) >= 7 and fav == 0 and conv == 0 and favoritos is not None:
        d += 0.01
    return round(min(0.25, max(0.15, d)), 3)


DIAS_VIEJO_APERTURA = 21     # a partir de 3 semanas publicado se puede abrir más de un 15 % por debajo
TECHO_APERTURA = 0.92         # aunque lo pedido ya nos sirva, se intenta un poco de rebaja (como el negociador)


def apertura_objetivo(*, pedido: float, maximo: float | None, objetivo: float | None,
                      dias_publicado: float | None, descuento_viejo: float) -> tuple[float, float]:
    """(apertura, descuento máximo usado). La apertura apunta a `objetivo` (precio de compra que da
    `rent_objetivo`), sin bajar del 15 % por debajo de lo pedido salvo anuncio viejo (≥ 21 días: hasta
    `descuento_viejo`, 15-25 %), sin pasar del 92 % de lo pedido y nunca por encima del máximo."""
    viejo = dias_publicado is not None and dias_publicado >= DIAS_VIEJO_APERTURA
    desc_max = max(0.15, descuento_viejo) if viejo else 0.15
    piso = pedido * (1 - desc_max)
    techo = pedido * TECHO_APERTURA
    x = min(techo, max(objetivo if objetivo is not None else 0.0, piso))
    a = _redondeo_oferta(x)
    if a < piso - 1e-9:                      # el redondeo hacia abajo no puede saltarse el piso
        paso = 5 if x >= 100 else (1 if x >= 20 else 0.1)
        a = round(math.ceil(piso / paso) * paso, 1)
    if maximo is not None:
        a = min(a, maximo)
    return float(a), round(desc_max, 3)


def apertura_de(pedido: float, maximo: float | None, descuento: float) -> float:
    a = _redondeo_oferta(pedido * (1 - descuento))
    if maximo is not None:
        a = min(a, maximo)
    return a


# ───────────── banderas, riesgo y nota ─────────────
PESO_BANDERA = {
    "precio_sospechoso": 3, "demasiado_bueno": 1.5, "pago_fuera": 3, "vendedor_muchos_iguales": 2, "duda_funciona": 2,
    "defecto_mencionado": 2,
    "vendedor_nuevo": 1, "pocas_fotos": 1, "descripcion_vacia": 1, "arreglo_que_no_sabes_hacer": 1,
    "confianza_media": 1, "confianza_baja": 1, "anuncio_viejo": 0.5, "con_arreglo": 0.5, "sin_ubicacion": 0.5,
    "fuera_peninsula": 1.5,   # Canarias/Baleares/Ceuta/Melilla: envío caro, devoluciones lentas
    "canarias": 0, "baleares": 0, "ceuta_melilla": 0,   # cuál de ellas (aduana/DUA en Canarias, Ceuta y Melilla)
    "lejos_sin_envio": 1.5,   # hay que ir a buscarlo (coste de desplazamiento en el desglose)
    # No fiables (auditoría 12/11): riesgo alto, nota baja y fuera de `fiables=true`
    "sospecha_estafa": 5, "modelo_dudoso": 3, "incompleto": 3,
    "envio_fuera_wallapop": 3, "texto_repetido_otras_cuentas": 2, "cuenta_reciente": 1, "solo_envio": 1,
    # 13/11 (2.ª revisión): la descripción dice algo de riesgo que ninguna regla sabe interpretar («no sé si van»,
    # «cámaras a veces fallan») ⇒ que la lea Pau: riesgo medio y fuera de fiables=true
    "revisar_descripcion": 1.5,
    "pieza_no_original": 1.5,    # «la pantalla no es la original»: grado C como mucho y no se puede vender como original
    # 13/11 (Pau): casi todos los «chollos» eran de cuentas sin ninguna valoración (timos / cuentas nuevas)
    "vendedor_sin_valoraciones": 1.5, "vendedor_pocas_valoraciones": 0.5, "vendedor_denunciado": 1.5,
    "vendedor_sin_datos": 0,     # aún no se ha mirado su reputación: fuera de fiables hasta tenerla
}
# Banderas que sacan una oportunidad de `fiables=true` (la API las excluye). Además de las no fiables:
# pago o envío fuera de Wallapop, cuenta de un racimo de altas recientes (13/11: 98 de 330 «ventas rápidas» eran
# de cuentas así, frente a 2 de 199 ventas confirmadas), descripción por revisar y pieza no original.
BANDERAS_FUERA_DE_FIABLES = ("confianza_baja", "precio_sospechoso", "demasiado_bueno", "sospecha_estafa", "modelo_dudoso", "incompleto",
                             "pago_fuera", "envio_fuera_wallapop", "cuenta_reciente", "revisar_descripcion",
                             "pieza_no_original", "vendedor_sin_valoraciones", "vendedor_sin_datos")
# Con cualquiera de estas la oportunidad nunca es fiable: riesgo alto, nota ≤ NOTA_MAX_NO_FIABLE, no se recomienda
BANDERAS_NO_FIABLES = ("sospecha_estafa", "modelo_dudoso", "incompleto")
NOTA_MAX_NO_FIABLE = 20.0

# ───────────── reputación del vendedor (tabla `vendedores`, la rellena el radar) ─────────────
VALORACIONES_POCAS = 3            # < 3 valoraciones: bandera leve
VALORACIONES_BUENA = 10           # ≥ 10 valoraciones y nota ≥ 4,5: suma a la nota
NOTA_VENDEDOR_BUENA = 4.5
BONO_REPUTACION = 5.0             # puntos de nota (0-100) por buena reputación
_SIN_VENDEDOR = object()


def vendedor_resumen(v: dict | None) -> dict | None:
    """Lo que se guarda en el desglose y enseña la interfaz: {"valoraciones","nota","vendidos","denuncias"}."""
    if not v or v.get("valoraciones") is None:
        return None
    return {"valoraciones": int(v["valoraciones"] or 0),
            "nota": round(float(v["nota"]), 2) if v.get("nota") is not None else None,
            "vendidos": int(v.get("vendidos") or 0), "denuncias": int(v.get("denuncias") or 0)}


def banderas_vendedor(v: dict | None) -> list[str]:
    """Banderas por la reputación del vendedor (fila de `vendedores` o None si aún no se ha mirado)."""
    r = vendedor_resumen(v)
    if r is None:
        return ["vendedor_sin_datos"]
    b = []
    if r["valoraciones"] == 0 and r["vendidos"] == 0:
        b.append("vendedor_sin_valoraciones")
    elif r["valoraciones"] < VALORACIONES_POCAS:
        b.append("vendedor_pocas_valoraciones")
    if r["denuncias"] > 0:
        b.append("vendedor_denunciado")
    return b


def buena_reputacion(v: dict | None) -> bool:
    r = vendedor_resumen(v)
    return bool(r and r["valoraciones"] >= VALORACIONES_BUENA and (r["nota"] or 0) >= NOTA_VENDEDOR_BUENA
                and r["denuncias"] == 0)


def motivos_estafa(*, anuncio: dict, precio_mercado: float | None, gemelos: int = 0, racimo: bool = False,
                   envio_fuera: bool = False, solo_envio: bool = False) -> list[str]:
    """Motivos de «sospecha de estafa» (lista vacía = ninguno). Auditoría 12/11: 4 iPhone 16 Pro Max a 520–530 €
    con 1 foto y el mismo texto desde 4 ciudades en 25 min; iPhone 18 Pro Max «nuevo» a 800 €; PS5 Pro solo
    por InPost; cuentas con ids casi consecutivos (recién creadas en tanda).
      gemelos  = anuncios de OTRAS cuentas con el mismo texto (o casi) publicados a ±48 h
      racimo   = la cuenta tiene «hermanas» de id casi consecutivo vistas esta semana (altas en tanda)"""
    precio = float(anuncio.get("precio") or 0)
    fotos = len(anuncio.get("imagenes") or [])
    r = precio / precio_mercado if precio_mercado else None
    m = []
    if gemelos >= 2 or (gemelos >= 1 and fotos <= 2):
        m.append("texto_repetido_otras_cuentas")
    if envio_fuera:
        m.append("envio_fuera_wallapop")
    if fotos <= 1 and precio >= 250 and r is not None and r < 0.85:
        m.append("una_foto_y_barato")
    if fotos <= 2 and r is not None and r < 0.70:
        m.append("muy_barato_pocas_fotos")
    if racimo and precio >= 250 and (fotos <= 2 or solo_envio or (r is not None and r < 0.85)):
        m.append("cuenta_reciente_cara")
    return m


def banderas_de(*, anuncio: dict, precio_mercado: float, confianza: str, via: str, se_hacer: bool | None,
                dias_publicado: float | None, iguales_vendedor: int, dias_vendedor: float | None,
                contexto: dict | None = None, vendedor=_SIN_VENDEDOR) -> list[str]:
    """`contexto` (de puntuar, opcional): {"gemelos": n, "racimo": bool, "sin_envio": bool} para la sospecha de estafa.
    `vendedor`: fila de `vendedores` (None = aún sin datos ⇒ «vendedor_sin_datos»); si no se pasa, no se mira."""
    texto = sin_tildes(f"{anuncio.get('titulo') or ''} {anuncio.get('descripcion') or ''}")
    ctx = contexto or {}
    b = []
    caro = precio_mercado and float(precio_mercado) >= 500
    if precio_mercado and (float(anuncio["precio"]) < 0.55 * precio_mercado
                           or (caro and float(anuncio["precio"]) < 0.70 * precio_mercado)):
        # 13/11: iPhone 17 Pro Max a 600 € con mercado de 1.000 € (y descripción genérica de una línea)
        b.append("precio_sospechoso")
    elif precio_mercado and float(anuncio["precio"]) >= 300 and float(anuncio["precio"]) < 0.80 * precio_mercado:
        # 13/11: en lo caro, > 20 % por debajo del mercado es lo típico del timo (iPhone 17 Pro Max a 780 € con
        # mercado de 1.000 €). Sale como chollo, pero no como fiable hasta que Pau lo mire.
        b.append("demasiado_bueno")
    if _PAGO_FUERA.search(texto):
        b.append("pago_fuera")
    if _DUDA_FUNCIONA.search(texto):
        b.append("duda_funciona")
    m = _DEFECTO.search(texto)
    if m and not _NEGACION.search(texto[max(0, m.start() - 16):m.start()]):
        b.append("defecto_mencionado")   # «cámara rota», «falla el wifi»: no excluye, pero hay que mirarlo
    limpio = _limpiar_norm(f"{anuncio.get('titulo') or ''}\n{anuncio.get('descripcion') or ''}")
    if _estado.riesgos_sin_resolver(limpio):
        b.append("revisar_descripcion")
    if _estado.tope_grado(limpio)[1] == "pieza_no_original":
        b.append("pieza_no_original")
    if len(anuncio.get("imagenes") or []) < 3:
        b.append("pocas_fotos")
    if len((anuncio.get("descripcion") or "").strip()) < 20:
        b.append("descripcion_vacia")
    if dias_vendedor is not None and dias_vendedor < 30:
        b.append("vendedor_nuevo")
    if iguales_vendedor >= 3:
        b.append("vendedor_muchos_iguales")
    if dias_publicado is not None and dias_publicado > 60:
        b.append("anuncio_viejo")
    if confianza == "media":
        b.append("confianza_media")
    elif confianza == "baja":
        b.append("confianza_baja")      # precio no fiable (p. ej. solo anuncios en venta): no se recomienda comprar
    if via == "B":
        b.append("con_arreglo")
        if se_hacer is False:
            b.append("arreglo_que_no_sabes_hacer")
    if anuncio.get("lat") is None:
        b.append("sin_ubicacion")
    zona = zona_de(anuncio.get("cp"))
    if zona:
        b += ["fuera_peninsula", zona]
    envio_fuera = _ENVIO_FUERA.search(texto) is not None
    solo_envio = _SOLO_ENVIO.search(texto) is not None
    if envio_fuera:
        b.append("envio_fuera_wallapop")
    elif solo_envio:
        b.append("solo_envio")
    if ctx.get("gemelos"):
        b.append("texto_repetido_otras_cuentas")
    if ctx.get("racimo"):
        b.append("cuenta_reciente")
    if motivos_estafa(anuncio=anuncio, precio_mercado=precio_mercado, gemelos=int(ctx.get("gemelos") or 0),
                      racimo=bool(ctx.get("racimo")), envio_fuera=envio_fuera, solo_envio=solo_envio):
        b.append("sospecha_estafa")
    probs = {str(p).lower() for p in (anuncio.get("problemas") or [])}
    b += [p for p in PROBLEMAS_NO_FIABLES if p in probs]
    if vendedor is not _SIN_VENDEDOR:
        b += banderas_vendedor(vendedor)
    return b


def no_fiable(banderas: list[str]) -> bool:
    return any(x in BANDERAS_NO_FIABLES for x in banderas)


def riesgo_de(banderas: list[str]) -> str:
    if no_fiable(banderas):
        return "alto"
    puntos = sum(PESO_BANDERA.get(x, 0) for x in banderas)
    if puntos >= 3:
        return "alto"
    if puntos >= 1.5:
        return "medio"
    return "bajo"


FACTOR_RIESGO = {"bajo": 1.0, "medio": 0.8, "alto": 0.55}
FACTOR_CONFIANZA = {"alta": 1.0, "media": 0.85, "baja": 0.0}


def nota_de(beneficio: float, rentabilidad: float, prob_14d: float, riesgo: str, confianza: str,
            sospechoso: bool = False) -> float:
    """Nota 0-100:
        100 × (0.40·Sb + 0.30·Sr + 0.30·Sp) × Fr × Fc × Fs
    Sb = 1 − e^(−beneficio/60)      (30 € → 0.39 · 60 € → 0.63 · 120 € → 0.86; satura, no premia lo enorme sin fin)
    Sr = 1 − e^(−rentabilidad/0.35) (20 % → 0.44 · 50 % → 0.76 · 100 % → 0.94)
    Sp = prob. de vender en 14 días
    Fr = riesgo bajo 1 · medio 0.8 · alto 0.55
    Fc = confianza alta 1 · media 0.85 · baja 0 (nunca se recomienda)
    Fs = 0.6 si el precio es sospechosamente bajo (< 55 % del mercado): casi siempre es un accesorio/juego
         mal identificado o un timo, y su «beneficio» enorme no debe colarlo arriba de la lista."""
    sb = 1 - math.exp(-max(0.0, beneficio) / 60)
    sr = 1 - math.exp(-max(0.0, rentabilidad) / 0.35)
    sp = max(0.0, min(1.0, prob_14d or 0))
    n = 100 * (0.40 * sb + 0.30 * sr + 0.30 * sp) * FACTOR_RIESGO[riesgo] * FACTOR_CONFIANZA.get(confianza, 0)
    if sospechoso:
        n *= 0.6
    return round(max(0.0, min(100.0, n)), 1)


def dias_desde(ts: datetime | None, ahora: datetime | None = None) -> float | None:
    if ts is None:
        return None
    ahora = ahora or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return round((ahora - ts).total_seconds() / 86400, 2)


def grado_mejora(grado: str | None, arreglo: dict) -> bool:
    """El arreglo tiene sentido si deja el artículo mejor de lo que está (o no toca grado)."""
    hasta = arreglo.get("grado_hasta")
    if not hasta or not grado:
        return True
    return ORDEN_GRADO.get(grado, 9) > ORDEN_GRADO.get(hasta, 9)
