"""Correcciones de Pau: corregir al sistema y que aprenda de ello.

Tipos (tabla `correcciones`, migración 170):
  ficha        «este anuncio es la ficha X»            valor {"ficha_id": 12}
  grado        «su estado real es B»                   valor {"grado": "B"}
  problema     roto, tienda, estafa, accesorio…       valor {"problema": "tienda"}  ("ninguno" = no tiene ninguno)
  venta_falsa  «esta venta no fue venta»               valor {}
  precio_venta «esta venta fue a X €»                  valor {"precio": 230}
  precio_ficha «el valor real de ficha+grado es X €»   valor {"ficha_id": 12, "grado": "B", "precio": 300} (30 días)
  chollo_falso «esto no es un chollo» (+ motivo)       valor {}

Efecto inmediato (`crear`): se escribe en el anuncio (normalizado_por='pau', que la renormalización respeta),
en la venta o en la oportunidad; y se devuelven las fichas/anuncios a recalcular (`recalcular_efecto`, que la
API lanza en segundo plano).

Aprendizaje:
  - normalizar (`superponer`): un anuncio nuevo con título (y descripción) casi iguales a otro que Pau corrigió
    ('ficha' o 'problema') recibe la misma corrección y queda con normalizado_por='aprendido:<id>'.
    Umbrales prudentes: parecido ≥ 0,85 con una corrección, o ≥ 0,75 si hay ≥ 2 correcciones (de anuncios
    distintos) que dicen lo mismo; los números del título (modelo, GB, referencia Lego) tienen que coincidir
    exactamente; deben compartir al menos la mitad de las palabras; títulos de menos de 3 palabras útiles no se
    aprenden; si las correcciones parecidas no
    coinciden entre sí, no se aplica nada.
  - ventas (`ajustar_ventas`): ventas falsas → peso 0; precio corregido → peso 1 a ese precio; y el vendedor con
    ventas marcadas falsas ve bajar el peso de sus otras «desapariciones» (×0,7 con una, ×0,4 con dos, 0 con ≥ 3).
  - precios (`precio_manual`): 'precio_ficha' manda en mercado.estimar mientras no caduque (fuente «manual»).
"""
from __future__ import annotations

import difflib
import json
import logging
import re
import time
import unicodedata

from .db import conn

log = logging.getLogger("segundea.correcciones")

TIPOS = ("ficha", "grado", "problema", "venta_falsa", "precio_venta", "precio_ficha", "chollo_falso")
GRADOS = ("A", "B", "C", "D")
DIAS_PRECIO_MANUAL = 30

# Lo que Pau elige → etiqueta de `anuncios.problemas` que entienden normalizar/mercado/oportunidades
PROBLEMAS = {
    "roto": "averia",
    "tienda": "tienda",
    "estafa": "estafa",
    "accesorio": "no_es_producto",
    "no_es_producto": "no_es_producto",
    "otro_pais": "fuera_de_espana",
    "incompleto": "incompleto",
    "icloud": "icloud",
    "para_piezas": "para_piezas",
    "ninguno": None,            # «no tiene ningún problema»: limpia los que pusieron las reglas
}
NO_SE_APRENDEN = {"otro_pais", "ninguno"}     # depende de cada anuncio, no del texto

# Aprendizaje por parecido
UMBRAL_UNA = 0.85
UMBRAL_VARIAS = 0.75
MIN_PALABRAS = 3
MIN_JACCARD = 0.5            # al menos la mitad de las palabras útiles del título en común
CONF_UNA, CONF_VARIAS = 0.8, 0.9
# Vendedor con ventas falsas: multiplicador del peso de sus otras desapariciones
FACTOR_VENDEDOR = {1: 0.7, 2: 0.4}            # ≥ 3 → 0
MOTIVOS_SEGUROS = ("vendido", "propia", "pau")


class ErrorCorreccion(ValueError):
    """Corrección no válida (texto en español para enseñarlo tal cual)."""


# ───────────────────────── texto ─────────────────────────
_VACIAS = {"de", "la", "el", "en", "con", "y", "a", "para", "por", "los", "las", "del", "un", "una", "se", "vendo",
           "venta", "muy", "color", "buen", "buena", "estado", "perfecto", "como", "nuevo", "nueva", "o", "mas", "sin", "al"}


def _limpio(s: str | None) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"(\d+)\s*(gb|tb|g)\b", r"\1gb", s)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()


def _raiz(w: str) -> str:
    """Raíz tosca para comparar («negra»/«negro», «mandos»/«mando»); los tokens con números se quedan igual."""
    if any(ch.isdigit() for ch in w) or len(w) <= 3:
        return w
    w = w[:-1] if w.endswith("s") else w
    return w[:-1] if len(w) > 3 and w[-1] in "aoe" else w


def _palabras(s: str) -> set[str]:
    return {_raiz(w) for w in s.split() if (w not in _VACIAS and len(w) > 1) or w.isdigit()}


def _numeros(s: str) -> set[str]:
    return {w for w in s.split() if any(ch.isdigit() for ch in w)}


def parecido(t1: str | None, d1: str | None, t2: str | None, d2: str | None) -> float:
    """0..1: cuánto se parecen dos anuncios (título y, si ambos la tienen, descripción).
    0 si los números del título (modelo, capacidad, referencia) no son exactamente los mismos o si el título
    tiene menos de MIN_PALABRAS palabras útiles (demasiado ambiguo para aprender)."""
    a, b = _limpio(t1), _limpio(t2)
    pa, pb = _palabras(a), _palabras(b)
    if len(pa) < MIN_PALABRAS or len(pb) < MIN_PALABRAS or _numeros(a) != _numeros(b):
        return 0.0
    jac = len(pa & pb) / len(pa | pb)
    if jac < MIN_JACCARD:
        return 0.0              # comparten pocas palabras: ni se mira más (y así va rápido)
    sec = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    tit = (jac + sec) / 2
    da, db = _limpio(d1)[:400], _limpio(d2)[:400]
    if len(da) >= 30 and len(db) >= 30:
        desc = difflib.SequenceMatcher(None, da, db, autojunk=False).ratio()
        return round(max(tit, 0.6 * tit + 0.4 * desc), 3)     # la descripción solo puede sumar
    return round(tit, 3)


# ───────────────────────── crear ─────────────────────────
def _num(v, que: str) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ErrorCorreccion(f"Falta {que} (un número)") from None
    if x <= 0 or x > 100000:
        raise ErrorCorreccion(f"{que.capitalize()} no es válido")
    return round(x, 2)


def _validar(c, tipo: str, anuncio: dict | None, valor: dict) -> dict:
    if tipo not in TIPOS:
        raise ErrorCorreccion(f"Tipo de corrección desconocido: {tipo}")
    v = dict(valor or {})
    if tipo != "precio_ficha" and anuncio is None:
        raise ErrorCorreccion("Falta el anuncio que corriges")
    if tipo == "ficha":
        try:
            fid = int(v.get("ficha_id"))
        except (TypeError, ValueError):
            raise ErrorCorreccion("Elige la ficha correcta") from None
        f = c.execute("select id, nombre from fichas where id=%s", (fid,)).fetchone()
        if not f:
            raise ErrorCorreccion(f"No existe la ficha {fid}")
        out = {"ficha_id": fid, "nombre": f["nombre"]}
        g = str(v.get("grado") or "").upper()
        if g:                        # opcional: de paso, el grado
            if g not in GRADOS:
                raise ErrorCorreccion("El grado tiene que ser A, B, C o D")
            out["grado"] = g
        return out
    if tipo == "grado":
        g = str(v.get("grado") or "").upper()
        if g not in GRADOS:
            raise ErrorCorreccion("El grado tiene que ser A, B, C o D")
        return {"grado": g}
    if tipo == "problema":
        p = str(v.get("problema") or "").strip().lower()
        if p not in PROBLEMAS:
            raise ErrorCorreccion(f"Problema desconocido «{p}». Opciones: {', '.join(PROBLEMAS)}")
        return {"problema": p, "etiqueta": PROBLEMAS[p]}
    if tipo == "precio_venta":
        if anuncio["estado"] in ("activo", "reservado"):
            raise ErrorCorreccion("Ese anuncio sigue en venta: aún no hay venta que corregir")
        return {"precio": _num(v.get("precio"), "el precio de venta")}
    if tipo == "venta_falsa":
        return {}
    if tipo == "precio_ficha":
        fid = v.get("ficha_id") or (anuncio or {}).get("ficha_id")
        g = str(v.get("grado") or (anuncio or {}).get("grado") or "").upper()
        try:
            fid = int(fid)
        except (TypeError, ValueError):
            raise ErrorCorreccion("Falta la ficha del precio") from None
        if not c.execute("select 1 from fichas where id=%s", (fid,)).fetchone():
            raise ErrorCorreccion(f"No existe la ficha {fid}")
        if g not in GRADOS:
            raise ErrorCorreccion("El grado tiene que ser A, B, C o D")
        return {"ficha_id": fid, "grado": g, "precio": _num(v.get("precio"), "el precio")}
    return {}           # chollo_falso


def crear(tipo: str, valor: dict | None = None, anuncio_id: str | None = None, motivo: str | None = None,
          quien: str = "pau") -> dict:
    """Guarda la corrección y aplica su efecto inmediato en la base. Devuelve
    {"correccion": fila, "recalcular": {"fichas": [...], "anuncios": [...]}} (lo que hay que recalcular después)."""
    with conn() as c:
        a = None
        if anuncio_id:
            a = c.execute("""select id, titulo, descripcion, nicho, vendedor_id, ficha_id, grado, problemas, estado,
                                    normalizado_por, conf_norm, proxima_revision from anuncios where id=%s""",
                          (anuncio_id,)).fetchone()
            if a is None:
                raise ErrorCorreccion(f"El anuncio {anuncio_id} no existe")
        v = _validar(c, tipo, a, valor or {})
        ficha_id = v.get("ficha_id") if tipo in ("ficha", "precio_ficha") else (a or {}).get("ficha_id")
        grado = v.get("grado") or (a or {}).get("grado")
        antes = _foto_antes(c, tipo, a)
        fila = c.execute(
            """insert into correcciones (quien, anuncio_id, tipo, valor, motivo, titulo, descripcion, nicho, vendedor_id,
                                         ficha_id, grado, caduca_en, antes)
               values (%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,
                       case when %s = 'precio_ficha' then now() + make_interval(days => %s) end, %s::jsonb)
               returning *""",
            (quien, anuncio_id, tipo, json.dumps(v), (motivo or "").strip() or None,
             (a or {}).get("titulo"), (a or {}).get("descripcion"), (a or {}).get("nicho"),
             (a or {}).get("vendedor_id"), ficha_id, grado if grado in GRADOS else None,
             tipo, DIAS_PRECIO_MANUAL, json.dumps(antes, default=str))).fetchone()
        recal = _aplicar(c, fila, a)
    _olvidar_cache()
    return {"correccion": fila, "recalcular": recal}


def _foto_antes(c, tipo: str, a: dict | None) -> dict:
    if a is None:
        return {}
    out = {"anuncio": {k: a[k] for k in ("ficha_id", "grado", "problemas", "estado", "normalizado_por", "conf_norm")}}
    if tipo in ("venta_falsa", "precio_venta", "ficha", "grado"):
        v = c.execute("select * from ventas where anuncio_id=%s", (a["id"],)).fetchone()
        out["venta"] = dict(v) if v else None
    if tipo == "chollo_falso":
        o = c.execute("select estado from oportunidades where anuncio_id=%s", (a["id"],)).fetchone()
        out["oportunidad"] = o["estado"] if o else None
    return out


def _aplicar(c, corr: dict, a: dict | None) -> dict:
    """Efecto inmediato de una corrección recién creada. Devuelve qué recalcular."""
    tipo, v = corr["tipo"], corr["valor"]
    fichas: set[int] = set()
    anuncios: list[str] = []
    if a is not None:
        anuncios.append(a["id"])
        if a["ficha_id"]:
            fichas.add(a["ficha_id"])
    if tipo in ("ficha", "grado", "problema"):
        r = {"ficha_id": a["ficha_id"], "grado": a["grado"], "problemas": list(a["problemas"] or []), "conf": 1.0}
        _superponer_una(c, r, corr)
        reabrir = a["estado"] == "descartado" and not ({"no_es_producto", "fuera_de_espana"} & set(r["problemas"]))
        c.execute("""update anuncios set ficha_id=%s, grado=%s, problemas=%s::jsonb, conf_norm=1,
                            normalizado_por='pau', normalizado_en=now(),
                            estado = case when %s then 'activo' else estado end,
                            proxima_revision = case when %s then now() else proxima_revision end
                     where id=%s""",
                  (r["ficha_id"], r["grado"], json.dumps(r["problemas"]), reabrir, reabrir, a["id"]))
        if r["ficha_id"]:
            fichas.add(r["ficha_id"])
        # la venta de ese anuncio (si la hay) se mueve con él
        c.execute("update ventas set ficha_id=%s, grado=%s where anuncio_id=%s and not propia",
                  (r["ficha_id"], r["grado"], a["id"]))
        if tipo == "problema" and r["problemas"]:
            c.execute("update ventas set peso=0 where anuncio_id=%s and not propia", (a["id"],))
    elif tipo in ("venta_falsa", "precio_venta"):
        _ajustar_venta(c, corr)
    elif tipo == "precio_ficha":
        fichas.add(v["ficha_id"])
        anuncios += [x["id"] for x in c.execute(
            """select id from anuncios where ficha_id=%s and grado=%s and estado='activo'
               order by primera_vez desc limit 200""", (v["ficha_id"], v["grado"])).fetchall()]
    elif tipo == "chollo_falso":
        c.execute("""update oportunidades set estado='descartada',
                            desglose = desglose || jsonb_build_object('correccion',
                                jsonb_build_object('id', %s::int, 'tipo', 'chollo_falso', 'motivo', %s::text))
                     where anuncio_id=%s""", (corr["id"], corr["motivo"], a["id"]))
        anuncios = []           # descartada a mano: no se vuelve a puntuar
    if tipo in ("venta_falsa", "precio_venta", "precio_ficha", "ficha", "grado") and fichas:
        # el precio de mercado cambia: también las demás oportunidades vivas de esas fichas
        anuncios += [x["anuncio_id"] for x in c.execute(
            """select o.anuncio_id from oportunidades o join anuncios a on a.id=o.anuncio_id
               where a.ficha_id = any(%s) and o.estado in ('nueva','vista') limit 200""", (list(fichas),)).fetchall()]
    return {"fichas": sorted(fichas), "anuncios": list(dict.fromkeys(anuncios))}


def _ajustar_venta(c, corr: dict) -> None:
    aid = corr["anuncio_id"]
    if corr["tipo"] == "venta_falsa":
        c.execute("update ventas set peso=0, motivo='falsa_pau' where anuncio_id=%s and not propia", (aid,))
        return
    precio = corr["valor"]["precio"]
    c.execute("""insert into ventas (anuncio_id, ficha_id, grado, precio, peso, motivo, dias, fecha, propia)
                 select a.id, a.ficha_id, a.grado, %s, 1, 'pau',
                        extract(epoch from coalesce(a.fin_en, a.ultima_vez) - coalesce(a.publicado_en, a.primera_vez)) / 86400,
                        coalesce(a.fin_en, a.ultima_vez, now()), false
                 from anuncios a where a.id=%s
                 on conflict (anuncio_id) do update set precio=excluded.precio, peso=1, motivo='pau'
                 where not ventas.propia""", (precio, aid))


# ───────────────────────── deshacer ─────────────────────────
def deshacer(correccion_id: int) -> dict:
    """Marca la corrección como no aplicada y deshace su efecto. Devuelve {"correccion", "recalcular"}."""
    with conn() as c:
        corr = c.execute("select * from correcciones where id=%s for update", (correccion_id,)).fetchone()
        if corr is None:
            raise KeyError(correccion_id)
        if not corr["aplicada"]:
            return {"correccion": corr, "recalcular": {"fichas": [], "anuncios": []}, "ya_estaba": True}
        corr = c.execute("""update correcciones set aplicada=false, deshecha_en=now() where id=%s returning *""",
                         (correccion_id,)).fetchone()
        antes = corr["antes"] or {}
        aid, tipo = corr["anuncio_id"], corr["tipo"]
        fichas = {x for x in (corr["ficha_id"], (antes.get("anuncio") or {}).get("ficha_id")) if x}
        anuncios = [aid] if aid else []
        if tipo in ("venta_falsa", "precio_venta") and aid:
            v = antes.get("venta")
            if v:
                c.execute("""update ventas set precio=%s, peso=%s, motivo=%s where anuncio_id=%s and not propia""",
                          (v["precio"], v["peso"], v["motivo"], aid))
            else:
                c.execute("delete from ventas where anuncio_id=%s and not propia", (aid,))
            for otra in c.execute("""select * from correcciones where anuncio_id=%s and aplicada
                                     and tipo in ('venta_falsa','precio_venta') order by creada_en""", (aid,)).fetchall():
                _ajustar_venta(c, otra)
        elif tipo == "chollo_falso" and aid:
            c.execute("""update oportunidades set estado=%s, desglose = desglose - 'correccion'
                         where anuncio_id=%s and estado='descartada'""",
                      ((antes.get("oportunidad") or "nueva"), aid))
        # anuncios que aprendieron de ella: se vuelven a normalizar (sin ella)
        aprendidos = [r["id"] for r in c.execute(
            "select id from anuncios where normalizado_por=%s", (f"aprendido:{correccion_id}",)).fetchall()]
    _olvidar_cache()
    if tipo in ("ficha", "grado", "problema"):
        anuncios += aprendidos
        _renormalizar(anuncios, antes)
        with conn() as c:
            fichas |= {r["ficha_id"] for r in c.execute(
                "select ficha_id from anuncios where id = any(%s) and ficha_id is not null", (anuncios,)).fetchall()}
    return {"correccion": corr, "recalcular": {"fichas": sorted(fichas), "anuncios": anuncios}}


def _renormalizar(ids: list[str], antes: dict) -> None:
    from .normalizar import normalizar_anuncio
    for aid in ids:
        try:
            normalizar_anuncio(aid)
        except Exception:      # noqa: BLE001 — un anuncio raro no impide deshacer
            log.exception("renormalizar %s al deshacer", aid)
    # si al corregir se reabrió o se descartó, el anuncio corregido vuelve a como estaba
    estado_antes = (antes.get("anuncio") or {}).get("estado")
    if not ids or not estado_antes:
        return
    with conn() as c:
        a = c.execute("select estado, problemas from anuncios where id=%s", (ids[0],)).fetchone()
        if not a or a["estado"] == estado_antes or "descartado" not in (a["estado"], estado_antes):
            return
        if estado_antes != "descartado" and {"no_es_producto", "fuera_de_espana"} & set(a["problemas"] or []):
            return              # las reglas también dicen que sobra: que lo descarte el motor
        c.execute("""update anuncios set estado=%s,
                            proxima_revision = case when %s = 'descartado' then null else now() end
                     where id=%s""", (estado_antes, estado_antes, ids[0]))


# ───────────────────────── recálculo ─────────────────────────
def recalcular_efecto(recal: dict) -> dict:
    """Recalcula el precio de las fichas afectadas y vuelve a puntuar los anuncios (en segundo plano)."""
    out = {"fichas": 0, "puntuados": 0, "errores": 0}
    try:
        from .mercado import recalcular
        for fid in recal.get("fichas") or []:
            try:
                recalcular(fid)
                out["fichas"] += 1
            except Exception:  # noqa: BLE001
                out["errores"] += 1
                log.exception("recalcular ficha %s tras corrección", fid)
    except ImportError:
        pass
    try:
        from .oportunidades import puntuar
        for aid in recal.get("anuncios") or []:
            try:
                puntuar(aid)
                out["puntuados"] += 1
            except Exception:  # noqa: BLE001
                out["errores"] += 1
                log.exception("puntuar %s tras corrección", aid)
    except ImportError:
        pass
    return out


# ───────────────────────── normalizar: superponer y aprender ─────────────────────────
_cache: dict = {"en": 0.0, "filas": []}
CACHE_SEG = 60


def _olvidar_cache() -> None:
    _cache["en"] = 0.0


def _aprendibles(c) -> list[dict]:
    if time.monotonic() - _cache["en"] > CACHE_SEG:
        _cache["filas"] = [dict(r) for r in c.execute(
            """select k.id, k.anuncio_id, k.tipo, k.valor, k.titulo, k.descripcion, k.nicho, f.nicho as ficha_nicho
               from correcciones k left join fichas f on f.id = k.ficha_id
               where k.aplicada and k.tipo in ('ficha','problema') and k.titulo is not null
               order by k.creada_en desc limit 5000""").fetchall()
            if not (r["tipo"] == "problema" and r["valor"].get("problema") in NO_SE_APRENDEN)]
        _cache["en"] = time.monotonic()
    return _cache["filas"]


def _superponer_una(c, r: dict, corr: dict, aprendida: bool = False) -> None:
    """Aplica una corrección ('ficha'/'grado'/'problema') sobre un resultado de normalizar `r` (in situ).
    `aprendida`: viene de otro anuncio parecido ⇒ solo la ficha/problema, nunca el grado (es de cada objeto)."""
    v = corr["valor"]
    probs = list(r.get("problemas") or [])
    if corr["tipo"] == "ficha":
        r["ficha_id"] = v["ficha_id"]
        f = c.execute("select clave, nombre, nicho from fichas where id=%s", (v["ficha_id"],)).fetchone()
        if f:
            r.update(clave=f["clave"], nombre=f["nombre"], nicho=f["nicho"])
        if v.get("grado") and not aprendida:
            r["grado"] = v["grado"]
        # Pau dice qué producto es: fuera las dudas de las reglas sobre el modelo
        probs = [p for p in probs if p not in ("no_es_producto", "modelo_dudoso", "precio_incoherente")]
    elif corr["tipo"] == "grado":
        r["grado"] = v["grado"]
    elif corr["tipo"] == "problema":
        etiqueta = PROBLEMAS.get(v.get("problema"))
        if v.get("problema") == "ninguno":
            probs = []
        elif etiqueta and etiqueta not in probs:
            probs.append(etiqueta)
    r["problemas"] = probs


def superponer(a: dict, r: dict) -> dict:
    """Tras las reglas (o la IA): aplica las correcciones de Pau de ESTE anuncio (normalizado_por='pau') o, si no
    tiene, las aprendidas de anuncios casi iguales (normalizado_por='aprendido:<id>'). Nunca falla: sin tabla o
    con error, devuelve `r` tal cual."""
    try:
        with conn() as c:
            propias = c.execute("""select * from correcciones where anuncio_id=%s and aplicada
                                   and tipo in ('ficha','grado','problema') order by creada_en, id""",
                                (a["id"],)).fetchall() if a.get("id") else []
            if propias:
                for k in propias:
                    _superponer_una(c, r, k)
                r.update(conf=1.0, normalizado_por="pau", motivo=f"{r.get('motivo')}|pau")
                return r
            return _aprender(c, a, r)
    except Exception as e:  # noqa: BLE001 — normalizar no puede caerse por esto
        log.warning("correcciones no aplicadas a %s: %s", a.get("id"), e)
        return r


def _clave_valor(k: dict):
    return ("ficha", k["valor"].get("ficha_id")) if k["tipo"] == "ficha" else ("problema", k["valor"].get("problema"))


def _aprender(c, a: dict, r: dict) -> dict:
    cands = []
    for k in _aprendibles(c):
        if k["anuncio_id"] == a.get("id"):
            continue
        if k["tipo"] == "ficha" and a.get("nicho") and k["ficha_nicho"] and a["nicho"] != k["ficha_nicho"]:
            continue
        s = parecido(a.get("titulo"), a.get("descripcion"), k["titulo"], k["descripcion"])
        if s >= UMBRAL_VARIAS:
            cands.append((s, k))
    if not cands:
        return r
    usados = []
    for tipo in ("ficha", "problema"):
        grupo = [(s, k) for s, k in cands if k["tipo"] == tipo]
        if not grupo:
            continue
        valores = {_clave_valor(k) for _, k in grupo}
        if tipo == "ficha" and len(valores) > 1:
            continue                    # correcciones parecidas que no coinciden: no se aprende nada
        for val in valores:
            mismos = sorted(((s, k) for s, k in grupo if _clave_valor(k) == val), key=lambda x: -x[0])
            n_anuncios = len({k["anuncio_id"] or k["id"] for _, k in mismos})
            mejor, k = mismos[0]
            if mejor >= UMBRAL_UNA or n_anuncios >= 2:
                _superponer_una(c, r, k, aprendida=True)
                usados.append((mejor, n_anuncios, k))
    if not usados:
        return r
    mejor = max(usados, key=lambda x: (x[1], x[0]))
    conf = CONF_VARIAS if mejor[1] >= 2 else CONF_UNA
    r["conf"] = max(float(r.get("conf") or 0), conf) if any(k["tipo"] == "ficha" for *_, k in usados) else r["conf"]
    r["normalizado_por"] = f"aprendido:{mejor[2]['id']}"
    r["aprendido"] = [{"correccion_id": k["id"], "parecido": s, "coinciden": n} for s, n, k in usados]
    r["motivo"] = f"{r.get('motivo')}|aprendido:{','.join(str(k['id']) for *_, k in usados)}"
    return r


# ───────────────────────── ventas ─────────────────────────
def ajustar_ventas(c=None) -> int:
    """Re-aplica las correcciones de ventas tras detectar_ventas (que reescribe la tabla) y baja el peso de las
    desapariciones de vendedores con ventas marcadas falsas. Devuelve nº de ventas tocadas."""
    def hacer(cx):
        n = 0
        for k in cx.execute("""select * from correcciones where aplicada and anuncio_id is not null
                               and tipo in ('venta_falsa','precio_venta') order by creada_en, id""").fetchall():
            _ajustar_venta(cx, k)
            n += 1
        for v in cx.execute("""select vendedor_id, count(distinct anuncio_id) n from correcciones
                               where aplicada and tipo='venta_falsa' and vendedor_id is not null
                               group by vendedor_id""").fetchall():
            factor = FACTOR_VENDEDOR.get(int(v["n"]), 0.0)
            r = cx.execute("""update ventas s set peso = round((s.peso * %s)::numeric, 3) from anuncios a
                              where a.id = s.anuncio_id and a.vendedor_id = %s and not s.propia
                                and s.motivo <> all(%s) and s.motivo <> 'falsa_pau' and s.peso > 0""",
                           (factor, v["vendedor_id"], list(MOTIVOS_SEGUROS)))
            n += r.rowcount
        return n
    try:
        if c is not None:
            return hacer(c)
        with conn() as cx:
            return hacer(cx)
    except Exception as e:  # noqa: BLE001 — sin tabla (base antigua) no se para mercado
        log.warning("ajustar_ventas: %s", e)
        return 0


# ───────────────────────── precios ─────────────────────────
def precio_manual(ficha_id: int, grado: str) -> dict | None:
    """Último 'precio_ficha' vigente de esa ficha y grado: {"correccion_id","precio","hasta","motivo","desde"}."""
    try:
        with conn() as c:
            k = c.execute("""select id, valor, motivo, creada_en, caduca_en from correcciones
                             where tipo='precio_ficha' and aplicada and ficha_id=%s and grado=%s
                               and (caduca_en is null or caduca_en > now())
                             order by creada_en desc, id desc limit 1""", (ficha_id, grado)).fetchone()
    except Exception as e:  # noqa: BLE001
        log.warning("precio_manual(%s,%s): %s", ficha_id, grado, e)
        return None
    if not k:
        return None
    return {"correccion_id": k["id"], "precio": float(k["valor"]["precio"]), "hasta": k["caduca_en"],
            "desde": k["creada_en"], "motivo": k["motivo"]}


def aplicar_precio_manual(r: dict, ficha_id: int, grado: str) -> dict:
    """Salida de mercado.estimar con el precio manual de Pau encima (si hay uno vigente): manda sobre el cálculo
    (fuente «manual», confianza alta). Se conserva la forma del cálculo (rango, p40, rápido, máximo, curva)
    escalada al precio manual, y los extras se aplican igual que al calculado."""
    if grado not in GRADOS:
        return r
    manual = precio_manual(ficha_id, grado)
    if not manual:
        return r
    from .mercado.estadistica import redondear_precio
    calc = r.get("precio")
    extras = sum(float(v) for k, v in (r.get("ajustes_aplicados") or {}).items()
                 if k.startswith("extra:") and isinstance(v, (int, float)))
    factor = (1 + extras / (float(calc) - extras)) if calc and float(calc) - extras > 0 else 1.0
    m = float(manual["precio"]) * factor
    k = m / float(calc) if calc else None

    def esc(v, defecto):
        return redondear_precio(float(v) * k) if (k and v is not None) else redondear_precio(m * defecto)
    rango = list(r.get("rango") or [None, None]) + [None, None]
    out = dict(r)
    out.update({
        "precio": redondear_precio(m),
        "rango": [esc(rango[0], 0.95), esc(rango[1], 1.05)],
        "p40": esc(r.get("p40"), 0.97), "rapido": esc(r.get("rapido"), 0.9), "maximo": esc(r.get("maximo"), 1.1),
        "curva": [{**pt, "precio": redondear_precio(float(pt["precio"]) * k)} for pt in (r.get("curva") or [])
                  if pt.get("precio") is not None] if k else [],
        "confianza": "alta", "fuente": "manual",
        "manual": {**manual, "precio_calculado": calc, "fuente_calculada": r.get("fuente"),
                   "confianza_calculada": r.get("confianza")},
    })
    return out


# ───────────────────────── lista ─────────────────────────
def listar(tipo: str | None = None, anuncio_id: str | None = None, ficha_id: int | None = None,
           incluir_deshechas: bool = False, limit: int = 100, offset: int = 0) -> dict:
    donde, p = [], {"limit": limit, "offset": offset}
    if tipo:
        donde.append("k.tipo = %(tipo)s")
        p["tipo"] = tipo
    if anuncio_id:
        donde.append("k.anuncio_id = %(aid)s")
        p["aid"] = anuncio_id
    if ficha_id:
        donde.append("k.ficha_id = %(fid)s")
        p["fid"] = ficha_id
    if not incluir_deshechas:
        donde.append("k.aplicada")
    where = ("where " + " and ".join(donde)) if donde else ""
    with conn() as c:
        total = c.execute(f"select count(*) n from correcciones k {where}", p).fetchone()["n"]
        items = c.execute(f"""
            select k.id, k.quien, k.creada_en, k.anuncio_id, k.tipo, k.valor, k.motivo, k.aplicada, k.deshecha_en,
                   coalesce(a.titulo, k.titulo) as titulo, (a.imagenes->>0) as foto, a.url, a.precio,
                   k.ficha_id, f.nombre as ficha_nombre, k.grado, k.caduca_en,
                   (k.caduca_en is not null and k.caduca_en <= now()) as caducada,
                   (select count(*) from anuncios x where x.normalizado_por = 'aprendido:' || k.id) as aprendidos
            from correcciones k left join anuncios a on a.id = k.anuncio_id left join fichas f on f.id = k.ficha_id
            {where} order by k.creada_en desc, k.id desc limit %(limit)s offset %(offset)s""", p).fetchall()
    return {"total": total, "items": items}
