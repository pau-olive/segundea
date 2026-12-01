"""Chollos: oportunidades 'nueva' con nota ≥ ajustes.aviso_nota_min y sin avisar → aviso 'chollo'."""
import json

from ..db import conn, ajuste
from .comun import euros, con_signo

EMOJI_NICHO = {"consolas": "", "moviles": "", "lego": ""}
MAX_POR_VUELTA = 15      # si hay más de golpe (p.ej. primer arranque) se agrupa el resto en un solo aviso


def _titulo(o: dict) -> str:
    nombre = o.get("ficha_nombre") or o["titulo"]
    if len(nombre) > 40:
        nombre = nombre[:39] + "…"
    emoji = EMOJI_NICHO.get(o.get("nicho") or "", "")
    prefijo = f"{emoji} " if emoji else ""
    return f"{prefijo}{nombre} · {con_signo(o['beneficio'])} · {euros(o['precio_compra'])}"


def _cuerpo(o: dict) -> str:
    d = o.get("desglose") or {}
    via = d.get(o["via"], {}) if isinstance(d, dict) else {}
    lineas = [o["titulo"][:120]]
    linea = f"Venta {euros(o['precio_venta'])} − compra {euros(o['precio_compra'])} − costes {euros(o['costes'])}"
    lineas.append(linea + f" = {con_signo(o['beneficio'])} ({round(float(o['rentabilidad']) * 100)} %)")
    if o["via"] == "B":
        arreglo = o.get("arreglo_nombre") or o.get("arreglo_id") or "arreglo"
        exito = via.get("exito")
        lineas.append(f"Vía B: {arreglo}" + (f" (éxito {round(float(exito) * 100)} %)" if exito else ""))
    extra = []
    if o.get("grado"):
        extra.append(f"grado {o['grado']}")
    if o.get("dias_venta") is not None:
        extra.append(f"se vende en ~{round(float(o['dias_venta']))} d")
    extra.append(f"riesgo {o['riesgo']}")
    extra.append(f"nota {round(float(o['nota']))}")
    lineas.append(" · ".join(extra))
    if o.get("apertura") is not None or o.get("maximo") is not None:
        lineas.append(f"Ofrece {euros(o.get('apertura'))} · máximo {euros(o.get('maximo'))}")
    donde = [x for x in (o.get("ciudad"), "envío" if o.get("envio") else None) if x]
    if donde:
        lineas.append(" · ".join(donde))
    return "\n".join(lineas)


def crear_avisos_chollos(limite: int = MAX_POR_VUELTA) -> int:
    """Crea los avisos de chollo pendientes y marca `avisada_en`. Devuelve cuántos ha creado."""
    nota_min = float(ajuste("aviso_nota_min", 70))
    creados = 0
    with conn() as c:
        filas = c.execute("""
            select o.*, a.titulo, a.nicho, a.url, a.imagenes, a.ciudad, a.envio, a.grado,
                   f.nombre as ficha_nombre, r.nombre as arreglo_nombre
              from oportunidades o
              join anuncios a on a.id = o.anuncio_id
              left join fichas f on f.id = a.ficha_id
              left join arreglos r on r.id = o.arreglo_id
             where o.estado = 'nueva' and o.avisada_en is null and o.nota >= %s
               and a.estado = 'activo'
             order by o.nota desc, o.beneficio desc
             for update of o skip locked""", (nota_min,)).fetchall()
        for o in filas[:limite]:
            fotos = o.get("imagenes") or []
            datos = {"anuncio_id": o["anuncio_id"], "url": o.get("url"), "foto": fotos[0] if fotos else None,
                     "nota": float(o["nota"]), "beneficio": float(o["beneficio"]),
                     "precio": float(o["precio_compra"]), "via": o["via"], "botones": True}
            c.execute("insert into avisos(tipo, titulo, cuerpo, datos) values ('chollo', %s, %s, %s::jsonb)",
                      (_titulo(o), _cuerpo(o), json.dumps(datos, default=str)))
            creados += 1
        resto = filas[limite:]
        if resto:
            mejor = max(float(o["beneficio"]) for o in resto)
            c.execute("insert into avisos(tipo, titulo, cuerpo, datos) values ('chollo', %s, %s, %s::jsonb)",
                      (f"{len(resto)} chollos más", f"Hay {len(resto)} oportunidades más con nota ≥ "
                       f"{round(nota_min)} (la mejor deja {con_signo(mejor)}). Míralas en la web.",
                       json.dumps({"agrupado": [o["anuncio_id"] for o in resto][:200]})))
            creados += 1
        if filas:
            c.execute("update oportunidades set avisada_en = now() where anuncio_id = any(%s)",
                      ([o["anuncio_id"] for o in filas],))
    return creados
