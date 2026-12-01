"""Mercado: fichas (productos) con su precio por grado, serie histórica, activos y ventas detectadas."""
from fastapi import APIRouter, Query

from ...db import conn
from ..comun import ok, modulo, ErrorApi, no_encontrado, SQL_FOTO, SQL_ANUNCIO_CORTO

router = APIRouter()

GRADOS = ("A", "B", "C", "D")

# Último cálculo de cada ficha+grado (la PK (ficha_id, grado, fecha) sirve para el DISTINCT ON)
SQL_ULTIMO_PRECIO = """select distinct on (p.ficha_id, p.grado) p.ficha_id, p.grado, p.fecha, p.mediana, p.p40,
       p.rapido, p.maximo, p.ventas_mes, p.dias_mediana, p.confianza, p.activos, p.n_comparables,
       p.fuente_ventas, p.ventas_mes_est, p.llegadas_dia, p.dias_venta_est, p.ajustes->'ventas_aprox' ventas_aprox
  from precios p where p.ficha_id = any(%s) order by p.ficha_id, p.grado, p.fecha desc"""


def _grado_corto(p: dict) -> dict:
    return {"precio": p["mediana"], "p40": p["p40"], "rapido": p["rapido"], "maximo": p["maximo"],
            "ventas_mes": p["ventas_mes"], "dias_mediana": p["dias_mediana"], "confianza": p["confianza"],
            "activos": p["activos"], "n_comparables": p["n_comparables"], "fecha": p["fecha"],
            "fuente_ventas": p["fuente_ventas"] or "reales", "ventas_mes_est": p["ventas_mes_est"],
            "llegadas_dia": p["llegadas_dia"], "dias_venta_est": p["dias_venta_est"],
            "ventas_aprox": p["ventas_aprox"]}


@router.get("/api/mercado/fichas")
def fichas(q: str | None = Query(None, max_length=100), nicho: str | None = None,
           limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    donde, p = [], {"limit": limit, "offset": offset}
    if nicho:
        donde.append("f.nicho = %(nicho)s")
        p["nicho"] = nicho
    if q and q.strip():
        p["q"] = q.strip()
        p["patron"] = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        donde.append("(f.nombre ilike %(patron)s or f.clave ilike %(patron)s or f.nombre %% %(q)s)")
        orden = "similarity(f.nombre, %(q)s) desc, ventas desc nulls last"
    else:
        orden = "ventas desc nulls last, f.nombre"
    where = ("where " + " and ".join(donde)) if donde else ""
    with conn() as c:
        filas = c.execute(f"""
            select f.id, f.nombre, f.nicho, f.clave, f.marca, f.modelo, f.variante,
                   (select sum(v.peso) from ventas v where v.ficha_id = f.id
                      and v.fecha > now() - interval '30 days') as ventas
            from fichas f {where} order by {orden}, f.id limit %(limit)s offset %(offset)s""", p).fetchall()
        ids = [f["id"] for f in filas]
        precios = c.execute(SQL_ULTIMO_PRECIO, (ids,)).fetchall() if ids else []
    por_ficha: dict[int, dict] = {}
    for pr in precios:
        por_ficha.setdefault(pr["ficha_id"], {})[pr["grado"]] = _grado_corto(pr)
    items = [{**{k: f[k] for k in ("id", "nombre", "nicho", "clave", "marca", "modelo", "variante")},
              "ventas_mes": f["ventas"], "grados": por_ficha.get(f["id"], {})} for f in filas]
    return ok({"items": items})


def _ficha(c, ficha_id: int) -> dict:
    f = c.execute("select * from fichas where id = %s", (ficha_id,)).fetchone()
    if not f:
        raise no_encontrado("La ficha")
    return f


@router.get("/api/mercado/fichas/{ficha_id}")
def ficha(ficha_id: int, dias: int = Query(120, ge=7, le=730)):
    with conn() as c:
        f = _ficha(c, ficha_id)
        ultimos = c.execute(SQL_ULTIMO_PRECIO, ([ficha_id],)).fetchall()
        serie = c.execute("""select fecha, grado, mediana, ventas_mes, activos from precios
                             where ficha_id = %s and fecha > current_date - %s order by fecha, grado""",
                          (ficha_id, dias)).fetchall()
        activos = c.execute(f"""select {SQL_ANUNCIO_CORTO} from anuncios a
                                where a.ficha_id = %s and a.estado in ('activo','reservado')
                                order by a.grado nulls last, a.precio limit 200""", (ficha_id,)).fetchall()
    # grados: mercado.estimar() de cada grado; si el módulo aún no está, el último cálculo guardado
    grados, error_mercado = {}, None
    try:
        estimar = modulo("mercado", "estimar")
    except ErrorApi as e:
        estimar, error_mercado = None, e.error
    guardados = {p["grado"]: p for p in ultimos}
    for g in GRADOS:
        if estimar:
            try:
                grados[g] = estimar(ficha_id, g, {})
                continue
            except Exception as e:
                error_mercado = f"mercado.estimar falló en el grado {g}: {e}"
        if g in guardados:
            grados[g] = {**_grado_corto(guardados[g]), "fuente": "precios"}
    return ok({"ficha": f, "grados": grados, "mercado_error": error_mercado, "serie": serie, "activos": activos})


@router.get("/api/mercado/fichas/{ficha_id}/ventas")
def ventas(ficha_id: int, grado: str | None = Query(None, pattern="^[A-D*]$"),
           limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)):
    with conn() as c:
        _ficha(c, ficha_id)
        items = c.execute(f"""
            select v.anuncio_id, a.titulo, v.precio, v.peso, v.motivo, v.dias, v.fecha, a.url, {SQL_FOTO} as foto,
                   v.grado, v.propia
            from ventas v join anuncios a on a.id = v.anuncio_id
            where v.ficha_id = %(f)s and (%(g)s::text is null or v.grado = %(g)s)
            order by v.fecha desc limit %(limit)s offset %(offset)s""",
                          {"f": ficha_id, "g": grado, "limit": limit, "offset": offset}).fetchall()
    return ok({"items": items})


@router.get("/api/mercado/medias")
def medias(grado: str | None = Query(None, pattern="^[A-D]$")):
    """Media de los precios (mediana por producto y estado) por nicho, con la variación frente a hace 7 días.
    Se calcula con el último cálculo de cada ficha+grado, así que se actualiza sola cuando el motor retasa."""
    with conn() as c:
        filas = c.execute("""
            with ult as (
              select distinct on (p.ficha_id, p.grado) p.ficha_id, p.grado, p.mediana, p.activos, p.fecha
                from precios p where p.mediana is not null and (%(g)s::text is null or p.grado = %(g)s)
               order by p.ficha_id, p.grado, p.fecha desc),
            antes as (
              select distinct on (p.ficha_id, p.grado) p.ficha_id, p.grado, p.mediana
                from precios p where p.mediana is not null and (%(g)s::text is null or p.grado = %(g)s)
                 and p.fecha <= current_date - 7
               order by p.ficha_id, p.grado, p.fecha desc)
            select f.nicho, count(distinct u.ficha_id) as fichas, round(avg(u.mediana)::numeric, 2) as media,
                   round((percentile_cont(0.5) within group (order by u.mediana))::numeric, 2) as mediana,
                   min(u.mediana) as minimo, max(u.mediana) as maximo, coalesce(sum(u.activos), 0) as activos,
                   max(u.fecha) as actualizado,
                   round(avg(a.mediana)::numeric, 2) as media_hace_7d,
                   round((100 * (avg(u.mediana) filter (where a.mediana is not null) / nullif(avg(a.mediana), 0) - 1))::numeric, 1) as variacion_7d
              from ult u join fichas f on f.id = u.ficha_id
              left join antes a on a.ficha_id = u.ficha_id and a.grado = u.grado
             group by f.nicho order by f.nicho""", {"g": grado}).fetchall()
        hora = c.execute("select now() as ahora").fetchone()["ahora"]
    return ok({"items": filas, "grado": grado, "calculado": hora})


@router.get("/api/mercado/fichas/{ficha_id}/comparables")
def comparables(ficha_id: int, grado: str = Query("B", pattern="^[A-D*]$")):
    """Los anuncios en los que se basa el precio de esa ficha y grado (los que entraron en el último cálculo,
    ya sin atípicos). `tipo`: «venta» si es una venta detectada, «en venta» si es un anuncio activo (precio pedido,
    al que se aplica un descuento), «ebay» si viene de vendidos de eBay."""
    with conn() as c:
        _ficha(c, ficha_id)
        pr = c.execute("""select fecha, mediana, p40, n_comparables, fuente, confianza, comparables
                          from precios where ficha_id = %s and grado = %s order by fecha desc limit 1""",
                       (ficha_id, grado)).fetchone()
        ids = [str(x) for x in ((pr or {}).get("comparables") or [])]
        anuncios = c.execute(f"""select {SQL_ANUNCIO_CORTO}, a.vendedor_id,
                                   v.precio as precio_venta, v.fecha as fecha_venta, v.motivo
                                 from anuncios a left join ventas v on v.anuncio_id = a.id
                                 where a.id = any(%s)""", (ids,)).fetchall() if ids else []
        externos = c.execute("""select id::text as id, fuente, titulo, url, precio, grado, fecha from externos
                                where id::text = any(%s)""", (ids,)).fetchall() if ids else []
    por_id = {a["id"]: {**a, "tipo": "venta" if a["precio_venta"] is not None else "en venta"} for a in anuncios}
    for e in externos:
        por_id[e["id"]] = {"id": e["id"], "titulo": e["titulo"] or e["fuente"], "url": e["url"], "precio": e["precio"],
                           "grado": e["grado"], "tipo": "ebay" if e["fuente"].startswith("ebay") else e["fuente"],
                           "fecha_venta": e["fecha"]}
    items = [por_id[i] for i in ids if i in por_id]
    resumen = None
    if pr:
        resumen = {k: pr[k] for k in ("fecha", "mediana", "p40", "n_comparables", "fuente", "confianza")}
    return ok({"grado": grado, "precio": resumen, "items": items})
