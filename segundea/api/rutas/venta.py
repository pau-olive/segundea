"""A la venta = stock en `fotos` (listo para publicar) o `publicado`.
GET /api/venta · POST /api/stock/{id}/publicar · /precio · /vendido"""
import datetime as dt
import json
import logging
import re

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ...db import conn
from ..comun import ErrorApi, ok, modulo, no_encontrado, MADRID
from .cuentas import cuentas_venta, _iva_activo
from .envios import crear_salida, uno as envio_uno
from .stock import _uno as stock_uno

log = logging.getLogger("segundea.api.venta")
router = APIRouter()

A_LA_VENTA = ("fotos", "publicado")
TERMINADO = ("vendido", "devuelto", "perdido")
DIAS_SIN_VENDER = 14


def _ahora() -> str:
    return dt.datetime.now(MADRID).isoformat(timespec="seconds")


def _f(x) -> float | None:
    return None if x is None else float(x)


def _redondear(v: float) -> float:
    try:
        from ...negociador.estrategia import redondear
        return redondear(v)
    except ImportError:
        return float(round(v))


def _estimar(ficha_id, grado, extras) -> dict | None:
    if not ficha_id:
        return None
    try:
        return modulo("mercado", "estimar")(ficha_id, grado or "B", extras or {})
    except Exception as e:  # noqa: BLE001  (sin mercado, la lista sale igual sin sugerencias)
        log.warning("estimar(%s,%s): %s", ficha_id, grado, e)
        return None


def beneficio_a(s: dict, precio: float, iva: bool, comision_pct: float) -> float:
    fila = {**s, "precio_venta": precio, "comision": comision_pct * precio, "envio_venta": s["envio_venta"] or 0}
    return round(cuentas_venta(fila, iva)["beneficio"], 2)


def precio_minimo(stock_id: int) -> float | None:
    """Precio mínimo aceptable (deja `neto_min` de su nicho sobre lo que costó): segundea.oportunidades."""
    try:
        from ...oportunidades import precio_minimo_venta
        return precio_minimo_venta(stock_id)
    except Exception as e:  # noqa: BLE001  (sin el módulo, se cae al suelo de «lo que costó»)
        log.warning("precio_minimo_venta(%s): %s", stock_id, e)
        return None


def recomendar(s: dict, dias: float | None, est: dict | None, coste: float,
               minimo: float | None = None) -> dict | None:
    """mantener / bajar / subir el precio publicado. «bajar» si lleva más días que la mediana de su ficha
    (o > 14 d) sin vender; nunca por debajo del precio mínimo aceptable (o, sin él, de lo que costó)."""
    precio = _f(s["precio_publicado"])
    if s["estado"] != "publicado" or precio is None or dias is None:
        return None
    est = est or {}
    rapido, sugerido = _f(est.get("rapido")), _f(est.get("precio"))
    mediana = _f(est.get("dias_mediana"))
    limite = min(mediana, DIAS_SIN_VENDER) if mediana else DIAS_SIN_VENDER
    if dias > limite:
        objetivo = rapido if rapido and rapido < precio else _redondear(precio * 0.93)
        suelo = minimo if minimo is not None else (_redondear(coste) if coste else 0)
        objetivo = max(objetivo, suelo)
        if objetivo < precio:
            ref = f"la mediana de su ficha es {mediana:.0f} d" if mediana else f"pasa de {DIAS_SIN_VENDER} d"
            return {"accion": "bajar", "precio": objetivo,
                    "motivo": f"lleva {dias:.0f} días publicado sin venderse ({ref})"}
        if minimo is not None:
            return {"accion": "mantener", "precio": precio,
                    "motivo": f"lleva {dias:.0f} días, pero bajar de {minimo:.0f} € dejaría menos del beneficio mínimo"}
        return {"accion": "mantener", "precio": precio,
                "motivo": f"lleva {dias:.0f} días, pero bajar más sería vender por debajo de lo que costó"}
    if rapido and est.get("confianza") in ("alta", "media") and precio < rapido * 0.95:
        return {"accion": "subir", "precio": sugerido or rapido,
                "motivo": f"está por debajo del precio de venta rápida ({rapido:.0f} €)"}
    return {"accion": "mantener", "precio": precio, "motivo": "precio en línea con el mercado"}


@router.get("/api/venta")
def venta():
    with conn() as c:
        filas = c.execute("""
            select s.*, coalesce(a.imagenes->>0, s.fotos->>0) as foto, f.nombre as ficha_nombre,
                   coalesce(f.nicho, a.nicho) as nicho, a.extras as extras,
                   extract(epoch from now() - s.publicado_en) / 86400 as dias_pub
            from stock s left join anuncios a on a.id = s.anuncio_id left join fichas f on f.id = s.ficha_id
            where s.estado = any(%s) order by s.publicado_en asc nulls last, s.id""", (list(A_LA_VENTA),)).fetchall()
        # contadores de nuestro anuncio, si el radar lo sigue (anuncios 'wallapop:<item_id>')
        ids = [f"{p.get('plataforma')}:{p['item_id']}" for s in filas for p in (s["plataformas"] or [])
               if p.get("item_id")]
        seguidos = {r["id"]: r for r in c.execute(
            "select id, vistas, favoritos, conversaciones from anuncios where id = any(%s)", (ids,)).fetchall()} \
            if ids else {}
        iva = _iva_activo(c)
        r = c.execute("select valor from ajustes where clave = 'comision_venta_pct'").fetchone()
        comision_pct = float(r["valor"]) if r and isinstance(r["valor"], (int, float)) else 0.0
    items = []
    for s in filas:
        est = _estimar(s["ficha_id"], s["grado"], s["extras"])
        dias = None if s["dias_pub"] is None else round(float(s["dias_pub"]), 1)
        coste = sum(float(s[k] or 0) for k in ("precio_compra", "coste_envio", "coste_arreglo"))
        cont = {"vistas": None, "favoritos": None, "conversaciones": None}
        for p in s["plataformas"] or []:
            seg = seguidos.get(f"{p.get('plataforma')}:{p.get('item_id')}") or p
            for k in cont:
                if seg.get(k) is not None:
                    cont[k] = (cont[k] or 0) + int(seg[k])
        sugerido = _f((est or {}).get("precio")) or _f(s["precio_sugerido"])
        precio_ref = _f(s["precio_publicado"]) or sugerido
        fila = {k: v for k, v in s.items() if k not in ("dias_pub", "extras")}
        minimo = precio_minimo(s["id"])
        items.append({**fila, "dias_publicado": dias, "precio_sugerido": sugerido, "precio_minimo": minimo,
                      "precio_rapido": _f((est or {}).get("rapido")), "confianza": (est or {}).get("confianza"),
                      **cont, "coste_total": round(coste, 2),
                      "recomendacion": recomendar(s, dias, est, coste, minimo),
                      "beneficio_si_vende": beneficio_a(s, precio_ref, iva, comision_pct) if precio_ref else None})
    return ok({"items": items})


def _stock(c, stock_id: int) -> dict:
    s = c.execute("select * from stock where id = %s for update", (stock_id,)).fetchone()
    if not s:
        raise no_encontrado("Esa pieza de stock")
    return s


RE_WALLAPOP = re.compile(r"^https?://(?:[a-z]+\.)?wallapop\.com/item/([^/?#]+)", re.I)


def item_wallapop(c, url: str) -> tuple[str | None, str | None]:
    """(item_id, slug) de una url de Wallapop. La url lleva el slug, no el id interno: si el radar ya ha visto
    ese anuncio se saca el item_id de `anuncios`; si la url trae el id pelado (sin guiones), vale ese."""
    m = RE_WALLAPOP.match(url.strip())
    if not m:
        return None, None
    slug = m.group(1)
    r = c.execute("""select item_id from anuncios where plataforma = 'wallapop'
                     and (url = %s or url = %s or item_id = %s) limit 1""",
                  (url.strip(), "https://es.wallapop.com/item/" + slug, slug)).fetchone()
    if r:
        return r["item_id"], slug
    return (slug if "-" not in slug else None), slug


class Publicar(BaseModel):
    precio: float = Field(..., gt=0, le=100000)
    plataforma: str = Field("wallapop", min_length=2, max_length=40, pattern="^[a-z0-9_]+$")
    url: str | None = Field(None, max_length=1000)
    item_id: str | None = Field(None, max_length=100)


@router.post("/api/stock/{stock_id}/publicar")
def publicar(stock_id: int, cuerpo: Publicar):
    with conn() as c:
        s = _stock(c, stock_id)
        if s["estado"] in TERMINADO:
            raise ErrorApi(409, f"Está {s['estado']}: no se puede publicar")
        item_id, slug = cuerpo.item_id, None
        if cuerpo.url and cuerpo.plataforma == "wallapop":
            if not RE_WALLAPOP.match(cuerpo.url.strip()):
                raise ErrorApi(422, "Esa url no es de un anuncio de Wallapop (https://es.wallapop.com/item/...)")
            encontrado, slug = item_wallapop(c, cuerpo.url)
            item_id = item_id or encontrado
        entrada = {"plataforma": cuerpo.plataforma, "url": cuerpo.url, "item_id": item_id, "slug": slug,
                   "precio": cuerpo.precio, "desde": _ahora()}
        # una entrada por plataforma: republicar en la misma la sustituye
        plataformas = [p for p in (s["plataformas"] or []) if p.get("plataforma") != cuerpo.plataforma] + [entrada]
        est = _estimar(s["ficha_id"], s["grado"], {})
        c.execute("""update stock set estado = 'publicado', precio_publicado = %s,
                       publicado_en = coalesce(publicado_en, now()), plataformas = %s::jsonb,
                       precio_sugerido = coalesce(%s, precio_sugerido) where id = %s""",
                  (cuerpo.precio, json.dumps(plataformas, ensure_ascii=False), (est or {}).get("precio"), stock_id))
        if item_id and cuerpo.plataforma == "wallapop":
            # es NUESTRO anuncio: fuera del mercado ya (no debe contar como comparable ni como venta)
            c.execute("""update anuncios set estado = 'descartado', proxima_revision = null
                         where id = %s""", (f"wallapop:{item_id}",))
            c.execute("delete from ventas where anuncio_id = %s and not propia", (f"wallapop:{item_id}",))
        return ok(stock_uno(c, stock_id))


class Precio(BaseModel):
    precio: float = Field(..., gt=0, le=100000)


@router.post("/api/stock/{stock_id}/precio")
def precio(stock_id: int, cuerpo: Precio):
    with conn() as c:
        s = _stock(c, stock_id)
        if s["estado"] != "publicado":
            raise ErrorApi(409, "Solo se cambia el precio de lo que está publicado")
        antes = _f(s["precio_publicado"])
        if antes is not None and abs(antes - cuerpo.precio) < 0.005:
            return ok(stock_uno(c, stock_id))
        bajadas = (s["bajadas"] or []) + [{"de": antes, "a": cuerpo.precio, "en": _ahora()}]
        plataformas = [{**p, "precio": cuerpo.precio} for p in (s["plataformas"] or [])]
        c.execute("update stock set precio_publicado = %s, bajadas = %s::jsonb, plataformas = %s::jsonb where id = %s",
                  (cuerpo.precio, json.dumps(bajadas), json.dumps(plataformas, ensure_ascii=False), stock_id))
        fuera = stock_uno(c, stock_id)
    # lo decide Pau: se deja, pero se avisa si queda por debajo del mínimo aceptable
    minimo = precio_minimo(stock_id)
    fuera = {**fuera, "precio_minimo": minimo}
    if minimo is not None and cuerpo.precio < minimo:
        fuera["aviso"] = f"{cuerpo.precio:.0f} € está por debajo del precio mínimo aceptable ({minimo:.0f} €)"
    return ok(fuera)


class Vendido(BaseModel):
    precio: float = Field(..., gt=0, le=100000)
    comision: float | None = Field(None, ge=0, le=10000)
    envio: float | None = Field(None, ge=0, le=1000)
    en_mano: bool = False
    # por dónde se vendió (DAC7). Por defecto la última plataforma publicada; en mano → 'en_mano' (no cuenta)
    plataforma: str | None = Field(None, min_length=2, max_length=40, pattern="^[a-z0-9_]+$")


def registrar_venta_propia(ficha_id: int | None) -> bool:
    """La venta propia entra en `ventas` (propia=true) como la lee segundea.mercado.ventas desde stock,
    y se recalcula el precio de su ficha. Si el mercado falla, lo recogerá su próxima vuelta."""
    try:
        from ...mercado import ventas as mv
        with conn() as c:
            mv._sincronizar_propias(c)
    except Exception as e:  # noqa: BLE001
        log.warning("venta propia no sincronizada ahora (la recogerá el motor): %s", e)
        return False
    if ficha_id:
        try:
            modulo("mercado", "recalcular")(ficha_id)
        except Exception as e:  # noqa: BLE001
            log.warning("recalcular(%s) tras venta propia: %s", ficha_id, e)
    return True


@router.post("/api/stock/{stock_id}/vendido")
def vendido(stock_id: int, cuerpo: Vendido):
    with conn() as c:
        s = _stock(c, stock_id)
        if s["estado"] in TERMINADO:
            raise ErrorApi(409, f"Ya está {s['estado']}")
        comision = cuerpo.comision
        if comision is None:
            r = c.execute("select valor from ajustes where clave = 'comision_venta_pct'").fetchone()
            pct = float(r["valor"]) if r and isinstance(r["valor"], (int, float)) else 0.0
            comision = round(pct * cuerpo.precio, 2)
        plataforma = cuerpo.plataforma or ("en_mano" if cuerpo.en_mano else
                                           ((s["plataformas"] or [{}])[-1].get("plataforma") or None))
        c.execute("""update stock set estado = 'vendido', vendido_en = now(), precio_venta = %s, comision = %s,
                       envio_venta = %s, plataforma_venta = %s where id = %s""",
                  (cuerpo.precio, comision, cuerpo.envio or 0, plataforma, stock_id))
        envio_id = None if cuerpo.en_mano else crear_salida(c, stock_id)
    propia = registrar_venta_propia(s["ficha_id"])
    with conn() as c:
        return ok({**stock_uno(c, stock_id), "envio": envio_uno(c, envio_id) if envio_id else None,
                   "venta_propia": propia})
