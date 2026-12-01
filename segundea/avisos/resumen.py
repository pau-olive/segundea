"""Resumen diario a las 21:00 (hora de España): oportunidades del día, tratos, stock, beneficio del mes, salud."""
from datetime import datetime, time, timedelta

from ..db import conn, ajuste
from ..salud import aviso_sistema
from .envios import contadores as contadores_envios
from .comun import MADRID, ahora_madrid, leer_estado, poner_estado, euros, con_signo

HORA_RESUMEN = 21
ACTIVOS_STOCK = ("en_camino", "en_casa", "arreglando", "fotos", "publicado")


def construir(ahora=None) -> tuple[str, str, dict]:
    ahora = (ahora or ahora_madrid()).astimezone(MADRID)
    ini_dia = datetime.combine(ahora.date(), time(0), MADRID)
    ini_mes = ini_dia.replace(day=1)
    rebu = bool(ajuste("iva_rebu", True))
    p = {"dia": ini_dia, "fin": ini_dia + timedelta(days=1), "mes": ini_mes, "act": list(ACTIVOS_STOCK)}
    with conn() as c:
        op = c.execute("""select count(*) n, count(*) filter (where avisada_en is not null) avisadas,
                                 coalesce(sum(beneficio) filter (where estado in ('nueva','vista')), 0) potencial
                            from oportunidades where calculada_en >= %(dia)s and calculada_en < %(fin)s""", p).fetchone()
        mejores = c.execute("""select a.titulo, o.beneficio, o.precio_compra from oportunidades o
                                 join anuncios a on a.id=o.anuncio_id
                                where o.calculada_en >= %(dia)s and o.calculada_en < %(fin)s
                                  and o.estado in ('nueva','vista')
                                order by o.nota desc limit 3""", p).fetchall()
        anuncios = c.execute("select count(*) n from anuncios where primera_vez >= %(dia)s and primera_vez < %(fin)s",
                             p).fetchone()["n"]
        neg = c.execute("""select count(*) filter (where estado not in ('cerrada','perdida','cancelada')) activas,
                                  count(*) filter (where estado='cerrada' and actualizada_en >= %(dia)s) cerradas_hoy,
                                  count(*) filter (where estado='humano') humano
                             from negociaciones""", p).fetchone()
        st = c.execute("""select count(*) filter (where estado = any(%(act)s)) n,
                                 coalesce(sum(precio_compra+coste_envio+coste_arreglo) filter (where estado = any(%(act)s)),0) capital,
                                 count(*) filter (where comprado_en >= %(dia)s and comprado_en < %(fin)s) comprados_hoy,
                                 count(*) filter (where vendido_en >= %(dia)s and vendido_en < %(fin)s) vendidos_hoy
                            from stock""", p).fetchone()
        mes = c.execute("""select count(*) n, coalesce(sum(precio_venta),0) ingresos,
                                  coalesce(sum(precio_venta - precio_compra - coste_envio - coste_arreglo
                                               - comision - envio_venta), 0) bruto,
                                  coalesce(sum(greatest(precio_venta - precio_compra, 0)), 0) margen
                             from stock where estado='vendido' and vendido_en >= %(mes)s and precio_venta is not null""",
                        p).fetchone()
        venta = c.execute("""select count(*) n, coalesce(sum(coalesce(precio_publicado,
                                        precio_compra + coste_envio + coste_arreglo)), 0) valor,
                                    count(*) filter (where estado='fotos') por_publicar
                               from stock where estado in ('fotos','publicado')""").fetchone()
        envios = contadores_envios(c)
        incidentes = c.execute("select titulo from avisos_incidentes where abierto order by desde").fetchall()
    beneficio_mes = float(mes["bruto"]) - (float(mes["margen"]) * 21 / 121 if rebu else 0)

    lineas = [f"Hoy: {anuncios} anuncios nuevos · {op['n']} oportunidades ({op['avisadas']} avisadas)"]
    for m in mejores:
        lineas.append(f"   · {m['titulo'][:45]} — {euros(m['precio_compra'])}, {con_signo(m['beneficio'])}")
    lineas.append(f"Tratos: {neg['activas']} negociaciones abiertas"
                  + (f" ({neg['humano']} esperan tu respuesta)" if neg["humano"] else "")
                  + f" · {neg['cerradas_hoy']} cerradas hoy · {st['comprados_hoy']} compras · {st['vendidos_hoy']} ventas")
    lineas.append(f"Stock: {st['n']} artículos · {euros(st['capital'])} invertidos")
    lineas.append(f"A la venta: {venta['n']} artículos · {euros(venta['valor'])}"
                  + (f" ({venta['por_publicar']} con fotos, sin publicar)" if venta["por_publicar"] else ""))
    if envios is not None:
        lineas.append(f"Envíos: {envios['por_enviar']} por enviar · {envios['en_camino_a_mi']} de camino a mí · "
                      f"{envios['sin_confirmar']} sin confirmar · {envios['incidencias']} incidencias")
    lineas.append(f"Mes: {mes['n']} vendidos · beneficio {con_signo(beneficio_mes)}"
                  + (" (con IVA REBU)" if rebu else ""))
    if incidentes:
        lineas.append("Salud: " + "; ".join(i["titulo"] for i in incidentes))
    else:
        lineas.append("Salud: todo en marcha")
    titulo = f"Resumen del {ahora.day}/{ahora.month}: {con_signo(beneficio_mes)} este mes"
    datos = {"fecha": ahora.date().isoformat(), "oportunidades": op["n"], "beneficio_mes": round(beneficio_mes, 2),
             "stock": st["n"], "incidentes": len(incidentes),
             "a_la_venta": {"n": venta["n"], "valor": float(venta["valor"])},
             "envios": dict(envios) if envios is not None else None}
    return titulo, "\n".join(lineas), datos


def resumen_si_toca(ahora=None, forzar: bool = False) -> bool:
    """Encola el resumen una vez al día a partir de las 21:00 de Madrid. True si lo ha encolado."""
    ahora = (ahora or ahora_madrid()).astimezone(MADRID)
    hoy = ahora.date().isoformat()
    if not forzar and (ahora.hour < HORA_RESUMEN or leer_estado("resumen_fecha") == hoy):
        return False
    titulo, cuerpo, datos = construir(ahora)
    poner_estado("resumen_fecha", hoy)
    aviso_sistema(titulo, cuerpo, tipo="resumen", **datos)
    return True
