"""Herramientas del asistente: definiciones para la API de Claude y su ejecución contra la base en vivo.

- HERRAMIENTAS es una lista FIJA (mismo orden y mismo texto siempre): forma parte del prefijo cacheado
  y del prefijo con el que se validan los bloques de pensamiento; si cambia, se pierde la caché.
- Cada herramienta valida su entrada (con `eager_input_streaming` la API ya no la valida) y devuelve
  un dict serializable. Los errores se devuelven como {"error": "..."} y se marcan is_error.
- Los módulos de otros agentes (normalizar, mercado, oportunidades, tareas) se importan DENTRO de
  cada herramienta, según las firmas de CONTRATO.md; si aún no existen se devuelve un error claro.
"""
from __future__ import annotations

import datetime as dt
import importlib
import json
import math
from decimal import Decimal
from zoneinfo import ZoneInfo

from ..db import ajuste, conn

ZONA = ZoneInfo("Europe/Madrid")
GRADOS = ["A", "B", "C", "D"]
# Problemas que descartan una compra (regla «nada muy roto»). Se compara por subcadena.
PROBLEMAS_FATALES = ["no_enciende", "no enciende", "para_piezas", "piezas", "pantalla_rota",
                     "pantalla rota", "icloud", "bloquead", "mojad", "sin_probar", "sin probar"]
MIN_COMPARABLES = 5


class ErrorHerramienta(Exception):
    """Error esperado (entrada mala, módulo ausente, sin datos): se devuelve a Claude como texto."""


# ───────────── Definiciones (lo que ve Claude) ─────────────

def _obj(props: dict, requeridos: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": requeridos or [],
            "additionalProperties": False}


_EXTRAS = {"type": "object",
           "description": "Extras del producto, p. ej. {\"mandos\": 2, \"caja\": true, \"juegos\": 3, "
                          "\"bateria\": 88}. Mismas claves que usa la normalización."}
_GRADO = {"type": "string", "enum": GRADOS,
          "description": "Estado: A como nuevo, B buen estado con uso, C marcas visibles, D muy usado."}
_NICHO = {"type": "string", "description": "Nicho: consolas, moviles o lego."}

HERRAMIENTAS: list[dict] = [
    {
        "name": "estimar_precio",
        "description": "Precio de venta realista de un producto en segunda mano, con rango, precio rápido "
                       "y máximo, confianza, nº de comparables, ventas/mes y días de venta. Pasa el texto "
                       "libre («ps5 digital con 2 mandos, buen estado») o, si ya los sabes, ficha_id + grado "
                       "+ extras. Si pasas ambos, ficha_id/grado/extras mandan sobre lo que se deduzca del texto.",
        "input_schema": _obj({
            "texto": {"type": "string", "description": "Descripción libre del producto."},
            "nicho": _NICHO,
            "ficha_id": {"type": "integer"},
            "grado": _GRADO,
            "extras": _EXTRAS,
        }),
    },
    {
        "name": "ver_mercado",
        "description": "Mercado de una ficha: último precio por grado, serie de la mediana y ventas/mes en "
                       "el tiempo, tendencia, anuncios activos ahora y temporada (ventas por mes del año).",
        "input_schema": _obj({
            "ficha_id": {"type": "integer"},
            "grado": _GRADO,
            "dias": {"type": "integer", "description": "Días hacia atrás de la serie (por defecto 90, máx. 365)."},
        }, ["ficha_id"]),
    },
    {
        "name": "buscar_fichas",
        "description": "Busca productos normalizados (fichas) por nombre y da su precio actual por grado. "
                       "Úsala para encontrar el ficha_id o comparar modelos.",
        "input_schema": _obj({
            "q": {"type": "string", "description": "Texto a buscar, p. ej. «iphone 13» o «75192»."},
            "nicho": _NICHO,
            "limit": {"type": "integer", "description": "Máximo de resultados (por defecto 8, máx. 25)."},
        }, ["q"]),
    },
    {
        "name": "buscar_oportunidades",
        "description": "Oportunidades de compra ya calculadas (anuncios activos con su beneficio, vía A/B, "
                       "riesgo, nota, apertura y máximo sugeridos), con filtros y orden.",
        "input_schema": _obj({
            "nicho": _NICHO,
            "via": {"type": "string", "enum": ["A", "B", "todas"]},
            "min_beneficio": {"type": "number"},
            "min_rentabilidad": {"type": "number", "description": "Fracción, p. ej. 0.25 = 25 %."},
            "max_precio": {"type": "number"},
            "riesgo": {"type": "array", "items": {"type": "string", "enum": ["bajo", "medio", "alto"]}},
            "envio": {"type": "boolean", "description": "Solo anuncios con envío."},
            "mano": {"type": "boolean", "description": "Solo dentro del radio para recoger en mano."},
            "estado": {"type": "array", "items": {"type": "string", "enum": [
                "nueva", "vista", "negociando", "aprobada", "comprada", "descartada", "caducada"]},
                "description": "Por defecto nueva y vista."},
            "orden": {"type": "string", "enum": ["nota", "beneficio", "rentabilidad", "dias", "recientes"]},
            "limit": {"type": "integer", "description": "Por defecto 10, máx. 25."},
        }),
    },
    {
        "name": "mi_stock",
        "description": "Lo que Pau tiene comprado: artículos por estado (en camino, en casa, arreglando, "
                       "publicado, vendido...), capital invertido y beneficio estimado.",
        "input_schema": _obj({
            "estado": {"type": "string", "enum": ["en_camino", "en_casa", "arreglando", "fotos", "publicado",
                                                  "vendido", "devuelto", "perdido"]},
            "limit": {"type": "integer", "description": "Por defecto 30, máx. 100."},
        }),
    },
    {
        "name": "mis_cuentas",
        "description": "Cuentas del negocio de un mes: vendidos, ingresos, costes, IVA REBU, beneficio real "
                       "frente al estimado, por nicho y últimos meses; más capital en stock, presupuesto y "
                       "actividad de hoy (oportunidades, negociaciones).",
        "input_schema": _obj({
            "mes": {"type": "string", "description": "AAAA-MM; por defecto el mes actual."},
        }),
    },
    {
        "name": "simular_compra",
        "description": "Simula comprar una ficha+grado a un precio: desglose completo de costes (envíos, "
                       "comisión, horas, arreglo, riesgo, IVA REBU, pérdidas), beneficio, rentabilidad, días "
                       "de venta, vía elegida y si cumple los mínimos de Pau.",
        "input_schema": _obj({
            "precio_compra": {"type": "number"},
            "ficha_id": {"type": "integer"},
            "grado": _GRADO,
            "extras": _EXTRAS,
            "arreglo_id": {"type": "string", "description": "Arreglo a aplicar (vía B), si lo hay."},
            "nicho": _NICHO,
        }, ["precio_compra", "ficha_id", "grado"]),
    },
    {
        "name": "tasar_foto",
        "description": "Tasa un producto que has visto en una foto. Pasa tu descripción de lo que ves "
                       "(producto, modelo, color/capacidad si se ve), el grado que estimas, los extras y los "
                       "problemas visibles; si Pau dice a qué precio se lo ofrecen, pásalo para simular la "
                       "compra. Devuelve identificación, precio y veredicto según las reglas del negocio.",
        "input_schema": _obj({
            "descripcion": {"type": "string"},
            "nicho": _NICHO,
            "grado": _GRADO,
            "extras": _EXTRAS,
            "problemas": {"type": "array", "items": {"type": "string"},
                          "description": "Daños o dudas visibles: pantalla_rota, golpes, falta_tapa..."},
            "precio_ofrecido": {"type": "number"},
        }, ["descripcion"]),
    },
    {
        "name": "ver_ajustes",
        "description": "Ajustes del negocio (beneficio y rentabilidad mínimos, presupuesto, topes, euro/hora, "
                       "envíos, límites de arreglo, zona...) y la lista de arreglos con coste y si Pau los sabe hacer.",
        "input_schema": _obj({}),
    },
    {
        "name": "pedir_actualizacion",
        "description": "Pone en cola una actualización de datos de mercado (volver a buscar en Wallapop) de "
                       "una ficha o de un nicho entero. Tarda minutos; tiene límite por hora.",
        "input_schema": _obj({
            "tipo": {"type": "string", "enum": ["ficha", "nicho"]},
            "id": {"type": "string", "description": "ficha_id (como texto) o nombre del nicho."},
        }, ["tipo", "id"]),
    },
]

for _h in HERRAMIENTAS:
    _h["eager_input_streaming"] = True   # la entrada llega en cuanto se genera; la validamos nosotros

NOMBRES = [h["name"] for h in HERRAMIENTAS]
_ESQUEMAS = {h["name"]: h["input_schema"] for h in HERRAMIENTAS}


# ───────────── Validación (la API no valida con eager_input_streaming) ─────────────

_TIPOS = {"string": str, "boolean": bool, "object": dict, "array": list}


def _validar(valor, esquema: dict, ruta: str) -> None:
    t = esquema.get("type")
    if t == "integer":
        ok = isinstance(valor, int) and not isinstance(valor, bool)
    elif t == "number":
        ok = isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor)
    elif t in _TIPOS:
        ok = isinstance(valor, _TIPOS[t])
    else:
        ok = True
    if not ok:
        raise ErrorHerramienta(f"'{ruta}' debe ser de tipo {t}")
    if "enum" in esquema and valor not in esquema["enum"]:
        raise ErrorHerramienta(f"'{ruta}' debe ser uno de {esquema['enum']}")
    if t == "object" and "properties" in esquema:
        for r in esquema.get("required", []):
            if r not in valor:
                raise ErrorHerramienta(f"falta '{r}'")
        for k, v in valor.items():
            if k not in esquema["properties"]:
                if esquema.get("additionalProperties") is False:
                    raise ErrorHerramienta(f"parámetro desconocido '{k}'")
                continue
            _validar(v, esquema["properties"][k], k)
    if t == "array" and "items" in esquema:
        for i, v in enumerate(valor):
            _validar(v, esquema["items"], f"{ruta}[{i}]")


def validar_entrada(nombre: str, entrada) -> dict:
    if nombre not in _ESQUEMAS:
        raise ErrorHerramienta(f"herramienta desconocida '{nombre}'")
    if not isinstance(entrada, dict):
        raise ErrorHerramienta("la entrada debe ser un objeto JSON")
    _validar(entrada, _ESQUEMAS[nombre], nombre)
    return entrada


# ───────────── Utilidades ─────────────

def _limpio(v):
    """Decimal/fechas → tipos JSON."""
    if isinstance(v, Decimal):
        f = float(v)
        return int(f) if f.is_integer() else round(f, 4)
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _limpio(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_limpio(x) for x in v]
    return v


def _modulo(nombre: str):
    try:
        return importlib.import_module(f"segundea.{nombre}")
    except ImportError as e:
        raise ErrorHerramienta(f"El módulo segundea.{nombre} aún no está disponible ({e}); "
                               "esta herramienta no puede responder todavía.") from e


def _funcion(modulo: str, funcion: str):
    m = _modulo(modulo)
    f = getattr(m, funcion, None)
    if f is None:
        raise ErrorHerramienta(f"segundea.{modulo}.{funcion} aún no está implementada.")
    return f


def _recortar_estimacion(e: dict | None) -> dict | None:
    """La salida de mercado.estimar sin listas largas (ahorra tokens)."""
    if not isinstance(e, dict):
        return e
    e = dict(e)
    comps = e.get("comparables")
    if isinstance(comps, list) and len(comps) > 5:
        e["comparables"] = comps[:5] + [f"... y {len(comps) - 5} más"]
    curva = e.get("curva")
    if isinstance(curva, list) and len(curva) > 8:
        paso = math.ceil(len(curva) / 8)
        e["curva"] = curva[::paso]
    return e


def _recortar_desglose(d: dict | None) -> dict | None:
    if isinstance(d, dict) and isinstance(d.get("precio_ref"), dict):
        d = dict(d)
        d["precio_ref"] = _recortar_estimacion(d["precio_ref"])
    return d


def _ajustes() -> dict:
    with conn() as c:
        return {r["clave"]: r["valor"] for r in c.execute("select clave, valor from ajustes").fetchall()}


def _fatales(problemas) -> list[str]:
    salida = []
    for p in problemas or []:
        t = str(p).lower()
        if any(f in t for f in PROBLEMAS_FATALES):
            salida.append(str(p))
    return salida


def _veredicto(estimacion: dict | None, desglose: dict | None, problemas=None) -> dict:
    """Aplica las reglas fijas del negocio. Nunca dice «compra» sin datos suficientes."""
    aj = _ajustes()
    motivos = []
    fatales = _fatales(problemas)
    if fatales:
        motivos.append(f"tiene problemas que descartan la compra: {', '.join(fatales)}")
    ref = estimacion or (desglose or {}).get("precio_ref") or {}
    n = ref.get("n_comparables")
    conf = ref.get("confianza")
    if conf == "baja" or n is None or n < MIN_COMPARABLES:
        motivos.append(f"confianza baja ({n if n is not None else 0} comparables, hacen falta {MIN_COMPARABLES})")
    if desglose:
        via = desglose.get("elegida")
        d = desglose.get(via) or {}
        ben, ren = d.get("beneficio"), d.get("rentabilidad")
        bmin = float(aj.get("beneficio_min_arreglo" if via == "B" else "beneficio_min", 30))
        rmin = float(aj.get("rentabilidad_min", 0.2))
        if ben is not None and float(ben) < bmin:
            motivos.append(f"beneficio {round(float(ben))} € < mínimo {bmin:g} €")
        if ren is not None and float(ren) < rmin:
            motivos.append(f"rentabilidad {float(ren):.0%} < mínima {rmin:.0%}")
        if via == "B" and d.get("arreglo_id"):
            with conn() as c:
                r = c.execute("select se_hacer from arreglos where id=%s", (d["arreglo_id"],)).fetchone()
            if r and not r["se_hacer"]:
                motivos.append(f"el arreglo {d['arreglo_id']} no lo sabes hacer")
        tope = aj.get("tope_articulo")
        if tope is not None and d.get("compra") is not None and float(d["compra"]) > float(tope):
            motivos.append(f"pasa del tope por artículo ({tope} €)")
    if motivos:
        return {"recomendable": False, "motivos": motivos}
    if not desglose:
        return {"recomendable": None, "motivos": ["sin precio de compra: solo hay valoración"]}
    return {"recomendable": True, "motivos": ["cumple tus mínimos; la compra la apruebas tú con visto bueno"]}


def _ficha(ficha_id: int) -> dict:
    with conn() as c:
        f = c.execute("select id, clave, nicho, marca, modelo, variante, nombre, atributos "
                      "from fichas where id=%s", (ficha_id,)).fetchone()
    if not f:
        raise ErrorHerramienta(f"no existe la ficha {ficha_id}")
    return f


def _ultimos_precios(c, ficha_ids: list[int]) -> dict[int, dict]:
    filas = c.execute("""
        select distinct on (ficha_id, grado) ficha_id, grado, fecha, mediana, p40, rapido, maximo,
               n_comparables, ventas_mes, dias_mediana, activos, tendencia, confianza
          from precios where ficha_id = any(%s)
         order by ficha_id, grado, fecha desc""", (ficha_ids,)).fetchall()
    out: dict[int, dict] = {}
    for r in filas:
        out.setdefault(r["ficha_id"], {})[r["grado"]] = {
            "precio": r["mediana"], "p40": r["p40"], "rapido": r["rapido"], "maximo": r["maximo"],
            "n_comparables": r["n_comparables"], "ventas_mes": r["ventas_mes"],
            "dias_mediana": r["dias_mediana"], "activos": r["activos"], "tendencia": r["tendencia"],
            "confianza": r["confianza"], "fecha": r["fecha"]}
    return out


# ───────────── Implementaciones ─────────────

def estimar_precio(texto: str | None = None, nicho: str | None = None, ficha_id: int | None = None,
                   grado: str | None = None, extras: dict | None = None) -> dict:
    if not texto and ficha_id is None:
        raise ErrorHerramienta("pasa 'texto' o 'ficha_id'")
    identificado = None
    notas = []
    if texto:
        identificar = _funcion("normalizar", "identificar")
        identificado = identificar(texto, nicho)
    if ficha_id is None:
        ficha_id = (identificado or {}).get("ficha_id")
        if ficha_id is None:
            return {"error": "No reconozco el producto en el texto.",
                    "identificado": _limpio(identificado),
                    "candidatas": buscar_fichas(texto, nicho, 5)["items"]}
    if grado is None:
        grado = (identificado or {}).get("grado")
        if grado is None:
            grado = "B"
            notas.append("grado no indicado: supongo B (buen estado)")
    if extras is None:
        extras = (identificado or {}).get("extras") or {}
    ficha = _ficha(ficha_id)
    estimar = _funcion("mercado", "estimar")
    estimacion = estimar(ficha_id, grado, extras)
    problemas = (identificado or {}).get("problemas") or []
    return _limpio({"ficha": {"id": ficha["id"], "nombre": ficha["nombre"], "nicho": ficha["nicho"]},
                    "grado": grado, "extras": extras, "problemas": problemas,
                    "conf_identificacion": (identificado or {}).get("conf"),
                    "estimacion": _recortar_estimacion(estimacion),
                    "veredicto": _veredicto(estimacion, None, problemas), "notas": notas})


def ver_mercado(ficha_id: int, grado: str | None = None, dias: int | None = None) -> dict:
    dias = max(7, min(int(dias or 90), 365))
    ficha = _ficha(ficha_id)
    desde = dt.datetime.now(ZONA).date() - dt.timedelta(days=dias)
    with conn() as c:
        ultimos = _ultimos_precios(c, [ficha_id]).get(ficha_id, {})
        q = ("select fecha, grado, mediana, ventas_mes, activos from precios "
             "where ficha_id=%s and fecha >= %s")
        params: list = [ficha_id, desde]
        if grado:
            q += " and grado=%s"
            params.append(grado)
        serie = c.execute(q + " order by grado, fecha", params).fetchall()
        temporada = c.execute("""
            select extract(month from fecha at time zone 'Europe/Madrid')::int as mes,
                   round(sum(peso), 1) as ventas, round(percentile_cont(0.5) within group (order by precio)::numeric, 0) as mediana
              from ventas where ficha_id=%s and (%s::text is null or grado=%s)
             group by 1 order by 1""", (ficha_id, grado, grado)).fetchall()
        activos = c.execute("""
            select grado, count(*) as n, min(precio) as min, percentile_cont(0.5) within group (order by precio) as mediana
              from anuncios where ficha_id=%s and estado='activo' group by grado order by grado""",
                            (ficha_id,)).fetchall()
    # serie: como mucho ~15 puntos por grado
    por_grado: dict[str, list] = {}
    for r in serie:
        por_grado.setdefault(r["grado"], []).append(
            {"fecha": r["fecha"], "mediana": r["mediana"], "ventas_mes": r["ventas_mes"], "activos": r["activos"]})
    for g, pts in por_grado.items():
        if len(pts) > 15:
            paso = math.ceil(len(pts) / 15)
            por_grado[g] = pts[::paso] + ([pts[-1]] if (len(pts) - 1) % paso else [])
    if grado:
        ultimos = {k: v for k, v in ultimos.items() if k == grado}
    return _limpio({"ficha": {"id": ficha["id"], "nombre": ficha["nombre"], "nicho": ficha["nicho"]},
                    "ultimo": ultimos, "serie": por_grado, "activos_ahora": activos,
                    "temporada": temporada,
                    "nota": None if ultimos else "sin precios calculados para esta ficha todavía"})


def buscar_fichas(q: str, nicho: str | None = None, limit: int | None = None) -> dict:
    limit = max(1, min(int(limit or 8), 25))
    palabras = [p for p in q.lower().split() if p]
    if not palabras:
        raise ErrorHerramienta("'q' está vacío")
    patrones = [f"%{p}%" for p in palabras]
    with conn() as c:
        filas = c.execute("""
            select id, nombre, nicho, clave,
                   greatest(word_similarity(%(q)s, nombre), word_similarity(%(q)s, clave)) as parecido
              from fichas
             where (%(nicho)s::text is null or nicho = %(nicho)s)
               and ((lower(nombre) like all(%(pat)s)) or (lower(clave) like all(%(pat)s))
                    or word_similarity(%(q)s, nombre) > 0.45)
             order by parecido desc, nombre limit %(lim)s""",
                          {"q": q, "nicho": nicho, "pat": patrones, "lim": limit}).fetchall()
        precios = _ultimos_precios(c, [f["id"] for f in filas]) if filas else {}
    items = [{"id": f["id"], "nombre": f["nombre"], "nicho": f["nicho"], "clave": f["clave"],
              "grados": {g: {k: v[k] for k in ("precio", "ventas_mes", "dias_mediana", "confianza",
                                                 "n_comparables", "activos")}
                         for g, v in precios.get(f["id"], {}).items()}}
             for f in filas]
    return _limpio({"items": items})


_ORDEN = {"nota": "o.nota desc", "beneficio": "o.beneficio desc", "rentabilidad": "o.rentabilidad desc",
          "dias": "o.dias_venta asc nulls last", "recientes": "a.publicado_en desc nulls last"}


def buscar_oportunidades(nicho: str | None = None, via: str | None = None, min_beneficio=None,
                         min_rentabilidad=None, max_precio=None, riesgo: list | None = None,
                         envio: bool | None = None, mano: bool | None = None, estado: list | None = None,
                         orden: str | None = None, limit: int | None = None) -> dict:
    limit = max(1, min(int(limit or 10), 25))
    zona = ajuste("zona", {}) or {}
    lat, lon = zona.get("lat"), zona.get("lon")
    dist = ("case when a.lat is null or %(lat)s::float8 is null then null else "
            "6371 * 2 * asin(sqrt(power(sin(radians(a.lat - %(lat)s::float8) / 2), 2) + "
            "cos(radians(%(lat)s::float8)) * cos(radians(a.lat)) * "
            "power(sin(radians(a.lon - %(lon)s::float8) / 2), 2))) end")
    donde = ["o.estado = any(%(estado)s)"]
    p = {"estado": estado or ["nueva", "vista"], "lat": lat, "lon": lon, "lim": limit}
    if nicho:
        donde.append("a.nicho = %(nicho)s"); p["nicho"] = nicho
    if via in ("A", "B"):
        donde.append("o.via = %(via)s"); p["via"] = via
    if min_beneficio is not None:
        donde.append("o.beneficio >= %(minb)s"); p["minb"] = min_beneficio
    if min_rentabilidad is not None:
        donde.append("o.rentabilidad >= %(minr)s"); p["minr"] = min_rentabilidad
    if max_precio is not None:
        donde.append("o.precio_compra <= %(maxp)s"); p["maxp"] = max_precio
    if riesgo:
        donde.append("o.riesgo = any(%(riesgo)s)"); p["riesgo"] = riesgo
    if envio is not None:
        donde.append("coalesce(a.envio, false) = %(envio)s"); p["envio"] = envio
    if mano:
        donde.append(f"({dist}) <= %(radio)s"); p["radio"] = zona.get("radio_km_mano", 30)
    where = " and ".join(donde)
    sql = f"""
        select o.anuncio_id, a.titulo, a.url, a.nicho, f.nombre as ficha_nombre, a.grado, a.ciudad, a.envio,
               a.publicado_en, o.via, o.arreglo_id, o.precio_compra, o.precio_venta, o.costes, o.beneficio,
               o.rentabilidad, o.dias_venta, o.prob_14d, o.riesgo, o.banderas, o.nota, o.apertura, o.maximo,
               o.estado, o.desglose -> 'precio_ref' ->> 'confianza' as confianza,
               (o.desglose -> 'precio_ref' ->> 'n_comparables')::int as n_comparables,
               round(({dist})::numeric, 1) as distancia_km, count(*) over () as total
          from oportunidades o join anuncios a on a.id = o.anuncio_id
          left join fichas f on f.id = a.ficha_id
         where {where}
         order by {_ORDEN.get(orden or 'nota', _ORDEN['nota'])} limit %(lim)s"""
    with conn() as c:
        filas = c.execute(sql, p).fetchall()
    total = filas[0]["total"] if filas else 0
    for f in filas:
        f.pop("total", None)
    return _limpio({"total": total, "items": filas})


_STOCK_VIVO = ("en_camino", "en_casa", "arreglando", "fotos", "publicado")


def mi_stock(estado: str | None = None, limit: int | None = None) -> dict:
    limit = max(1, min(int(limit or 30), 100))
    with conn() as c:
        resumen = c.execute("""
            select estado, count(*) as n,
                   sum(precio_compra + coste_envio + coste_arreglo) as invertido,
                   sum(beneficio_estimado) as beneficio_estimado
              from stock group by estado order by estado""").fetchall()
        items = c.execute("""
            select s.id, s.titulo, s.grado, s.estado, s.comprado_en, s.precio_compra, s.coste_envio,
                   s.coste_arreglo, s.arreglo_id, s.beneficio_estimado, s.precio_publicado, s.publicado_en,
                   s.vendido_en, s.precio_venta, f.nicho
              from stock s left join fichas f on f.id = s.ficha_id
             where (%s::text is null and s.estado = any(%s)) or s.estado = %s
             order by s.comprado_en desc limit %s""", (estado, list(_STOCK_VIVO), estado, limit)).fetchall()
    capital = sum(float(r["invertido"] or 0) for r in resumen if r["estado"] in _STOCK_VIVO)
    return _limpio({"capital_en_stock": round(capital, 2), "por_estado": resumen, "items": items,
                    "filtro": estado or "solo lo que no se ha vendido"})


def _mes_actual() -> str:
    return dt.datetime.now(ZONA).strftime("%Y-%m")


def mis_cuentas(mes: str | None = None) -> dict:
    mes = mes or _mes_actual()
    try:
        inicio = dt.datetime.strptime(mes + "-01", "%Y-%m-%d").replace(tzinfo=ZONA)
    except ValueError as e:
        raise ErrorHerramienta("'mes' debe ser AAAA-MM") from e
    fin = (inicio + dt.timedelta(days=32)).replace(day=1)
    aj = _ajustes()
    rebu = 21 / 121 if aj.get("iva_rebu", True) else 0
    neto = f"""(s.precio_venta - s.precio_compra - s.coste_envio - s.coste_arreglo - s.comision - s.envio_venta
                - {rebu} * greatest(s.precio_venta - s.precio_compra, 0))"""
    with conn() as c:
        tot = c.execute(f"""
            select count(*) as vendidos, coalesce(sum(s.precio_venta), 0) as ingresos,
                   coalesce(sum(s.precio_compra + s.coste_envio + s.coste_arreglo + s.comision + s.envio_venta), 0) as costes,
                   coalesce(sum({rebu} * greatest(s.precio_venta - s.precio_compra, 0)), 0) as iva_rebu,
                   coalesce(sum({neto}), 0) as beneficio, coalesce(sum(s.beneficio_estimado), 0) as beneficio_estimado
              from stock s where s.estado = 'vendido' and s.vendido_en >= %s and s.vendido_en < %s""",
                        (inicio, fin)).fetchone()
        por_nicho = c.execute(f"""
            select coalesce(f.nicho, 'sin ficha') as nicho, count(*) as vendidos, sum({neto}) as beneficio,
                   avg({neto} / nullif(s.precio_compra + s.coste_envio + s.coste_arreglo, 0)) as rentabilidad_media,
                   avg(extract(epoch from s.vendido_en - s.comprado_en) / 86400) as dias_medios
              from stock s left join fichas f on f.id = s.ficha_id
             where s.estado = 'vendido' and s.vendido_en >= %s and s.vendido_en < %s
             group by 1 order by beneficio desc nulls last""", (inicio, fin)).fetchall()
        por_mes = c.execute(f"""
            select to_char(s.vendido_en at time zone 'Europe/Madrid', 'YYYY-MM') as mes, count(*) as vendidos,
                   sum({neto}) as beneficio
              from stock s where s.estado = 'vendido' and s.vendido_en >= %s - interval '5 months' and s.vendido_en < %s
             group by 1 order by 1""", (inicio, fin)).fetchall()
        invertido = c.execute("""select coalesce(sum(precio_compra + coste_envio), 0) as v from stock
                                  where comprado_en >= %s and comprado_en < %s""", (inicio, fin)).fetchone()["v"]
        en_stock = c.execute("""select coalesce(sum(precio_compra + coste_envio + coste_arreglo), 0) as v, count(*) as n
                                  from stock where estado = any(%s)""", (list(_STOCK_VIVO),)).fetchone()
        hoy = dt.datetime.now(ZONA).replace(hour=0, minute=0, second=0, microsecond=0)
        actividad = c.execute("""
            select (select count(*) from oportunidades where estado in ('nueva','vista')) as oportunidades_abiertas,
                   (select count(*) from oportunidades where calculada_en >= %s and estado = 'nueva') as oportunidades_nuevas_hoy,
                   (select count(*) from negociaciones where estado in ('preparada','preguntando','ofertado','contraoferta','humano')) as negociaciones_activas,
                   (select count(*) from anuncios where primera_vez >= %s) as anuncios_nuevos_hoy""",
                              (hoy, hoy)).fetchone()
    est = float(tot["beneficio_estimado"] or 0)
    presupuesto = float(aj.get("presupuesto_mes", 0) or 0)
    return _limpio({
        "mes": mes, **tot,
        "acierto_pct": round(float(tot["beneficio"]) / est * 100, 1) if est else None,
        "por_nicho": por_nicho, "por_mes": por_mes,
        "invertido_mes": invertido, "presupuesto_mes": presupuesto,
        "disponible_mes": round(presupuesto - float(invertido), 2) if presupuesto else None,
        "capital_en_stock": en_stock["v"], "articulos_en_stock": en_stock["n"],
        "hoy": actividad,
    })


def simular_compra(precio_compra: float, ficha_id: int, grado: str, extras: dict | None = None,
                   arreglo_id: str | None = None, nicho: str | None = None) -> dict:
    if precio_compra <= 0:
        raise ErrorHerramienta("'precio_compra' debe ser mayor que 0")
    ficha = _ficha(ficha_id)
    simular = _funcion("oportunidades", "simular")
    desglose = simular(float(precio_compra), ficha_id, grado, extras or {}, arreglo_id, nicho or ficha["nicho"])
    return _limpio({"ficha": {"id": ficha["id"], "nombre": ficha["nombre"]}, "grado": grado,
                    "precio_compra": precio_compra, "desglose": _recortar_desglose(desglose),
                    "veredicto": _veredicto(None, desglose)})


def tasar_foto(descripcion: str, nicho: str | None = None, grado: str | None = None,
               extras: dict | None = None, problemas: list | None = None,
               precio_ofrecido: float | None = None) -> dict:
    identificar = _funcion("normalizar", "identificar")
    ident = identificar(descripcion, nicho) or {}
    todos_problemas = list(dict.fromkeys([*(ident.get("problemas") or []), *(problemas or [])]))
    ficha_id = ident.get("ficha_id")
    if ficha_id is None:
        return _limpio({"error": "No reconozco el producto con esa descripción.", "identificado": ident,
                        "candidatas": buscar_fichas(descripcion, nicho, 5)["items"],
                        "problemas": todos_problemas})
    grado = grado or ident.get("grado") or "B"
    extras_finales = {**(ident.get("extras") or {}), **(extras or {})}
    ficha = _ficha(ficha_id)
    estimar = _funcion("mercado", "estimar")
    estimacion = estimar(ficha_id, grado, extras_finales)
    salida = {"ficha": {"id": ficha["id"], "nombre": ficha["nombre"], "nicho": ficha["nicho"]},
              "grado": grado, "extras": extras_finales, "problemas": todos_problemas,
              "conf_identificacion": ident.get("conf"),
              "estimacion": _recortar_estimacion(estimacion),
              "no_comprobable_por_foto": ["que encienda y funcione", "bloqueos de cuenta (iCloud/PSN...)",
                                          "batería", "golpes no visibles"]}
    desglose = None
    if precio_ofrecido is not None:
        if precio_ofrecido <= 0:
            raise ErrorHerramienta("'precio_ofrecido' debe ser mayor que 0")
        simular = _funcion("oportunidades", "simular")
        desglose = simular(float(precio_ofrecido), ficha_id, grado, extras_finales, None, ficha["nicho"])
        salida["simulacion"] = _recortar_desglose(desglose)
    salida["veredicto"] = _veredicto(estimacion, desglose, todos_problemas)
    return _limpio(salida)


def ver_ajustes() -> dict:
    with conn() as c:
        arreglos = c.execute("""select id, nombre, nichos, coste_pieza, minutos, exito, activo, se_hacer
                                  from arreglos order by id""").fetchall()
    aj = _ajustes()
    aj.pop("ia_activa", None)
    return _limpio({"ajustes": aj, "arreglos": arreglos})


def pedir_actualizacion(tipo: str, id: str) -> dict:
    tareas = _modulo("tareas")
    crear = getattr(tareas, "crear_tarea", None)
    if crear is None:
        raise ErrorHerramienta("segundea.tareas.crear_tarea aún no está implementada.")
    if tipo == "ficha":
        try:
            fid = int(id)
        except ValueError as e:
            raise ErrorHerramienta("para tipo 'ficha', 'id' debe ser el número de ficha") from e
        _ficha(fid)
        t, params = "actualizar_ficha", {"ficha_id": fid}
    else:
        nichos = ajuste("nichos", []) or []
        if nichos and id not in nichos:
            raise ErrorHerramienta(f"nicho desconocido '{id}' (hay: {', '.join(nichos)})")
        t, params = "actualizar_nicho", {"nicho": id}
    limite = getattr(tareas, "LimiteSuperado", None)
    try:
        tarea_id = crear(t, params)
    except Exception as e:  # noqa: BLE001 — LimiteSuperado es del módulo tareas
        if limite is not None and isinstance(e, limite):
            return {"error": "Límite de actualizaciones por hora alcanzado.",
                    "reintentar_en_seg": getattr(e, "reintentar_en_seg", None)}
        raise
    return {"tarea_id": tarea_id, "tipo": t, "params": params,
            "nota": "en cola; tardará unos minutos en tener datos nuevos"}


FUNCIONES = {
    "estimar_precio": estimar_precio, "ver_mercado": ver_mercado, "buscar_fichas": buscar_fichas,
    "buscar_oportunidades": buscar_oportunidades, "mi_stock": mi_stock, "mis_cuentas": mis_cuentas,
    "simular_compra": simular_compra, "tasar_foto": tasar_foto, "ver_ajustes": ver_ajustes,
    "pedir_actualizacion": pedir_actualizacion,
}
assert list(FUNCIONES) == NOMBRES


def ejecutar(nombre: str, entrada) -> tuple[str, bool]:
    """Valida y ejecuta una herramienta. Devuelve (contenido JSON para el tool_result, es_error)."""
    try:
        args = validar_entrada(nombre, entrada)
        resultado = FUNCIONES[nombre](**args)
        es_error = isinstance(resultado, dict) and "error" in resultado and len(resultado) <= 2
        return json.dumps(resultado, ensure_ascii=False, default=str), es_error
    except ErrorHerramienta as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False), True
    except Exception as e:  # noqa: BLE001 — un fallo de una herramienta no tumba la conversación
        return json.dumps({"error": f"fallo interno en {nombre}: {type(e).__name__}: {e}"},
                          ensure_ascii=False), True
