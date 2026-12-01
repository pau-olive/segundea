"""Reputación de los vendedores (tabla `vendedores`): valoraciones, nota media, ventas y denuncias.

Solo se pide la de los vendedores de oportunidades visibles (nueva/vista) o en marcha (negociando),
sin datos o con datos de más de 24 h: nada de pedir los miles de vendedores del radar.
GET /users/{id}/stats  →  {"ratings":[{"type":"reviews","value":0-100}], "counters":[{"type":"publish"|"buys"|
"sells"|"reviews"|"sold"|"reports_received","value":n}], "rating_average":0-5}
(GET /users/{id} da 404 sin sesión: el perfil no se pide; `top` sale de anuncios.raw.is_top_profile.)

Al guardar datos nuevos, `oportunidades.puntuar_pendientes` (motor) vuelve a puntuar sus anuncios: compara
`vendedores.actualizado_en` con `oportunidades.calculada_en`.
"""
import json

from ..db import conn
from . import wallapop

REFRESCO = "24 hours"
ESTADOS_OPORTUNIDAD = ("nueva", "vista", "negociando")


def de_stats(d: dict) -> dict:
    """Respuesta de /users/{id}/stats → columnas."""
    cont = {x.get("type"): x.get("value") for x in d.get("counters") or [] if isinstance(x, dict)}

    def n(k):
        v = cont.get(k)
        return int(v) if isinstance(v, (int, float)) else None
    vendidos = [x for x in (n("sells"), n("sold")) if x is not None]
    nota = d.get("rating_average")
    return {"valoraciones": n("reviews"), "nota": float(nota) if isinstance(nota, (int, float)) else None,
            "vendidos": max(vendidos) if vendidos else None, "compras": n("buys"), "publicados": n("publish"),
            "denuncias": n("reports_received")}


def pendientes(limite: int) -> list[str]:
    """Vendedores de oportunidades visibles sin datos o con datos viejos: primero los que no tienen ninguno,
    luego los de mejor nota (lo que Pau ve arriba de la lista)."""
    with conn() as c:
        return [f["vendedor_id"] for f in c.execute(f"""
            select a.vendedor_id, max(o.nota) as nota, bool_or(v.id is null) as sin_datos
            from oportunidades o join anuncios a on a.id = o.anuncio_id
            left join vendedores v on v.id = a.vendedor_id
            where o.estado = any(%s) and a.estado in ('activo','reservado') and a.vendedor_id is not null
              and (v.id is null or v.actualizado_en < now() - interval '{REFRESCO}')
            group by a.vendedor_id
            order by sin_datos desc, nota desc nulls last
            limit %s""", (list(ESTADOS_OPORTUNIDAD), limite)).fetchall()]


def guardar(vendedor_id: str, d: dict) -> dict:
    """Guarda la reputación; devuelve las columnas guardadas."""
    f = de_stats(d)
    with conn() as c:
        top = c.execute("""select bool_or(coalesce((raw->'is_top_profile'->>'flag')::boolean, false)) t
                           from anuncios where vendedor_id = %s""", (vendedor_id,)).fetchone()["t"]
        c.execute("""insert into vendedores (id, valoraciones, nota, vendidos, compras, publicados, denuncias, top,
                       raw, actualizado_en)
                     values (%(id)s, %(valoraciones)s, %(nota)s, %(vendidos)s, %(compras)s, %(publicados)s,
                       %(denuncias)s, %(top)s, %(raw)s::jsonb, now())
                     on conflict (id) do update set valoraciones=excluded.valoraciones, nota=excluded.nota,
                       vendidos=excluded.vendidos, compras=excluded.compras, publicados=excluded.publicados,
                       denuncias=excluded.denuncias, top=coalesce(excluded.top, vendedores.top),
                       raw=excluded.raw, actualizado_en=now()""",
                  {**f, "id": vendedor_id, "top": top, "raw": json.dumps({"stats": d})})
    return f


def revisar_uno(vendedor_id: str) -> dict | None:
    """Pide las estadísticas de un vendedor y las guarda. None si Wallapop dice que no existe (cuenta borrada:
    se guarda vacía para no volver a pedirla hasta dentro de 24 h). Frenado/Pausado se propagan."""
    try:
        d = wallapop.pedir(f"/users/{vendedor_id}/stats", intentos=2)
    except wallapop.NoExiste:
        guardar(vendedor_id, {})
        return None
    return guardar(vendedor_id, d)
