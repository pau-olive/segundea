"""Avisos de envíos (Ampliación 9/11), un aviso por caso y sin repetir:

  plazo           venta (salida) sin enviar con el plazo_envio a menos de 24 h (o ya pasado)
  sin_confirmar   venta entregada hace más de 48 h y sin confirmar (el dinero sigue retenido)
  entrada_tarde   compra (entrada) que lleva más de 5 días sin llegar

El «sin repetir» se apoya en la propia tabla avisos: datos.caso = '<tipo>:<envio_id>'.
La tabla `envios` la crea la migración 110; si aún no existe, no se hace nada.
"""
import json

from ..db import conn
from .comun import MADRID, euros

SIN_ENVIAR = ("pendiente", "preparando")
LLEGADA_CERRADA = ("entregado", "confirmado", "devuelto")
HORAS_PLAZO = 24
HORAS_SIN_CONFIRMAR = 48
DIAS_ENTRADA = 5


def hay_envios(c) -> bool:
    return c.execute("select to_regclass('envios') is not null as hay").fetchone()["hay"]


def _hora(ts) -> str:
    return ts.astimezone(MADRID).strftime("%d/%m %H:%M") if ts else "—"


def _casos(c, ahora) -> list[tuple[str, str, str, dict]]:
    """[(caso, titulo, cuerpo, datos)] de todo lo que ahora merece aviso."""
    casos = []
    base = """select e.*, s.titulo, s.precio_venta, s.precio_compra, s.comprado_en, s.anuncio_id
                from envios e join stock s on s.id = e.stock_id"""
    for e in c.execute(base + """ where e.sentido='salida' and e.estado = any(%(sin)s)
                                    and e.plazo_envio is not null
                                    and e.plazo_envio < %(ahora)s + make_interval(hours => %(h)s)""",
                       {"sin": list(SIN_ENVIAR), "ahora": ahora, "h": HORAS_PLAZO}).fetchall():
        pasado = e["plazo_envio"] <= ahora
        casos.append((f"plazo:{e['id']}",
                      f"{'Plazo de envío PASADO' if pasado else 'Envía hoy'}: {e['titulo'][:40]}",
                      f"Vendido por {euros(e['precio_venta'])}. Plazo para enviarlo: {_hora(e['plazo_envio'])}"
                      f" y sigue «{e['estado']}».", e))
    for e in c.execute(base + """ where e.sentido='salida' and e.estado='entregado' and e.confirmado_en is null
                                    and e.entregado_en < %(ahora)s - make_interval(hours => %(h)s)""",
                       {"ahora": ahora, "h": HORAS_SIN_CONFIRMAR}).fetchall():
        casos.append((f"sin_confirmar:{e['id']}", f"Venta sin confirmar: {e['titulo'][:40]}",
                      f"Entregado el {_hora(e['entregado_en'])} y el comprador no ha confirmado en 48 h. "
                      f"Reclama la confirmación para liberar {euros(e['precio_venta'])}.", e))
    for e in c.execute(base + """ where e.sentido='entrada' and e.estado <> all(%(cerr)s)
                                    and coalesce(s.comprado_en, e.creado_en) < %(ahora)s - make_interval(days => %(d)s)""",
                       {"cerr": list(LLEGADA_CERRADA), "ahora": ahora, "d": DIAS_ENTRADA}).fetchall():
        desde = e["comprado_en"] or e["creado_en"]
        dias = int((ahora - desde).total_seconds() // 86400)
        seg = f" · seguimiento {e['transportista'] or ''} {e['seguimiento']}".rstrip() if e.get("seguimiento") else ""
        casos.append((f"entrada_tarde:{e['id']}", f"Compra sin llegar: {e['titulo'][:40]}",
                      f"Comprado por {euros(e['precio_compra'])} hace {dias} días y aún «{e['estado']}»{seg}. "
                      "Pregunta al vendedor o abre incidencia.", e))
    return casos


def crear_avisos_envios(ahora=None) -> int:
    """Encola los avisos de envíos que falten. Devuelve cuántos ha creado."""
    creados = 0
    with conn() as c:
        if not hay_envios(c):
            return 0
        ahora = ahora or c.execute("select now() n").fetchone()["n"]
        for caso, titulo, cuerpo, e in _casos(c, ahora):
            datos = {"caso": caso, "envio_id": e["id"], "stock_id": e["stock_id"], "sentido": e["sentido"],
                     "anuncio_id": e.get("anuncio_id")}
            r = c.execute("""insert into avisos(tipo, titulo, cuerpo, datos)
                             select 'envio', %s, %s, %s::jsonb
                              where not exists (select 1 from avisos where tipo='envio' and datos->>'caso' = %s)
                             returning id""", (titulo, cuerpo, json.dumps(datos, default=str), caso)).fetchone()
            creados += 1 if r else 0
    return creados


def contadores(c) -> dict | None:
    """Mismos contadores que GET /api/envios. None si aún no hay tabla envios."""
    if not hay_envios(c):
        return None
    return c.execute("""select count(*) filter (where sentido='salida' and estado = any(%(sin)s)) por_enviar,
                               count(*) filter (where sentido='entrada' and estado <> all(%(cerr)s)
                                                  and estado <> 'incidencia') en_camino_a_mi,
                               count(*) filter (where estado='incidencia') incidencias,
                               count(*) filter (where sentido='salida' and estado='entregado'
                                                  and confirmado_en is null) sin_confirmar
                          from envios""", {"sin": list(SIN_ENVIAR), "cerr": list(LLEGADA_CERRADA)}).fetchone()
