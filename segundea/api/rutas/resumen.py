"""GET /api/resumen: lo que sale arriba en la portada (mes, capital, hoy, negociaciones, avisos)."""
import datetime as dt

from fastapi import APIRouter

from ...db import conn
from ..comun import ok, mes_madrid, mas_meses, MADRID
from .cuentas import cuentas_mes, invertido_por_mes
from .envios import contadores

router = APIRouter()


@router.get("/api/resumen")
def resumen():
    mes = mes_madrid(None)
    hoy = dt.datetime.now(MADRID).date()
    with conn() as c:
        cm = cuentas_mes(c, mes)
        inv = invertido_por_mes(c, mes, mas_meses(mes, 1)).get(mes.strftime("%Y-%m"), 0.0)
        r = c.execute("""
            select
              (select coalesce(sum(precio_compra + coste_envio + coste_arreglo), 0) from stock
                 where estado not in ('vendido','devuelto','perdido')) as en_stock,
              (select valor from ajustes where clave = 'presupuesto_mes') as presupuesto,
              (select count(*) from oportunidades where estado in ('nueva','vista')) as oportunidades,
              (select count(*) from oportunidades o join anuncios a on a.id = o.anuncio_id
                 where o.estado in ('nueva','vista')
                   and a.primera_vez >= (%(hoy)s::date)::timestamp at time zone 'Europe/Madrid') as nuevas,
              (select count(*) from anuncios
                 where primera_vez >= (%(hoy)s::date)::timestamp at time zone 'Europe/Madrid') as anuncios_nuevos,
              (select count(*) from negociaciones
                 where estado not in ('cerrada','perdida','cancelada')) as negociaciones_activas,
              (select count(*) from avisos where not leido) as avisos_sin_leer,
              (select max(ultimo_ok) from salud where componente <> 'api') as ultimo_latido,
              (select max(ultima_vez) from anuncios) as ultimo_anuncio,
              (select count(*) from stock where estado in ('fotos','publicado')) as a_la_venta_n,
              (select coalesce(sum(coalesce(precio_publicado, precio_sugerido,
                                            precio_compra + coste_envio + coste_arreglo)), 0)
                 from stock where estado in ('fotos','publicado')) as a_la_venta_valor""", {"hoy": hoy}).fetchone()
        envios = contadores(c)
    presupuesto = float(r["presupuesto"]) if isinstance(r["presupuesto"], (int, float)) else 0.0
    return ok({
        "mes": {"beneficio": cm["beneficio"], "vendidos": cm["vendidos"], "ingresos": cm["ingresos"],
                "invertido": round(inv, 2)},
        "capital": {"en_stock": r["en_stock"], "disponible": round(max(0.0, presupuesto - inv), 2),
                    "presupuesto_mes": presupuesto},
        "hoy": {"oportunidades": r["oportunidades"], "nuevas": r["nuevas"], "anuncios_nuevos": r["anuncios_nuevos"]},
        "negociaciones_activas": r["negociaciones_activas"],
        "avisos_sin_leer": r["avisos_sin_leer"],
        "ultima_actualizacion": r["ultimo_latido"] or r["ultimo_anuncio"],
        "envios": envios,
        "a_la_venta": {"n": r["a_la_venta_n"], "valor": r["a_la_venta_valor"]},
    })
