"""Motor: encadena normalizar → ventas → precios → oportunidades, sin parar.

Ritmos:
  cada ~2 min   normalizar anuncios nuevos, puntuar oportunidades nuevas
  cada ~5 min   detectar ventas y recalcular SOLO las fichas con cambios
  cada noche    recalcular todas las fichas (03:30) y fuentes externas (04:30)
"""
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .db import conn
from .salud import fallo, latido

ES = ZoneInfo("Europe/Madrid")


def _fichas_con_cambios(desde: datetime) -> list[int]:
    with conn() as c:
        filas = c.execute("""
            select distinct a.ficha_id from anuncios a
            where a.ficha_id is not null
              and (a.ultima_revision >= %(d)s or a.primera_vez >= %(d)s or a.fin_en >= %(d)s
                   or a.normalizado_en >= %(d)s)
        """, {"d": desde}).fetchall()
    return [f["ficha_id"] for f in filas]


def _descartar_no_producto() -> int:
    """Lo que no es el producto (fundas, juegos sueltos, «busco»…) o es de fuera de España deja de seguirse:
    ahorra peticiones y no entra en oportunidades ni comparables."""
    with conn() as c:
        r = c.execute("""update anuncios set estado='descartado', proxima_revision=null
                         where estado in ('activo','reservado') and problemas ?| array['no_es_producto','fuera_de_espana']""")
        return r.rowcount


def _paso(nombre: str, fn, *a, **kw):
    """Ejecuta un paso; si falla, lo registra y sigue con el resto."""
    try:
        return fn(*a, **kw)
    except Exception as e:  # noqa: BLE001 — el motor nunca muere por un paso
        fallo(f"motor:{nombre}", e)
        return None


RECALCULO_UNA_A_UNA_MAX = 20


def vuelta(estado: dict) -> dict:
    from . import normalizar, mercado, oportunidades

    ahora = datetime.now(ES)
    datos = {}
    datos["normalizados"] = _paso("normalizar", normalizar.normalizar_pendientes, 500)
    datos["descartados"] = _paso("descartar", _descartar_no_producto)

    if time.monotonic() - estado.get("ult_ventas", 0) > 300:
        desde = estado.get("ult_ventas_ts") or ahora.replace(hour=0, minute=0)
        datos["ventas"] = _paso("ventas", mercado.detectar_ventas)
        fichas = _paso("fichas_cambio", _fichas_con_cambios, desde) or []
        # recalcular(f) carga y aprende de TODOS los datos cada vez: con muchas fichas cambiadas, una sola pasada
        # completa es muchísimo más rápida (12/11: 1.259 fichas una a una = > 1 h de vuelta; completa ≈ 2 min).
        if len(fichas) > RECALCULO_UNA_A_UNA_MAX:
            _paso("recalcular", mercado.recalcular, None)
        else:
            for f in fichas:
                _paso("recalcular", mercado.recalcular, f)
        datos["fichas_recalculadas"] = len(fichas)
        estado["ult_ventas"], estado["ult_ventas_ts"] = time.monotonic(), ahora

    hoy = ahora.date()
    if ahora.hour == 3 and ahora.minute >= 30 and estado.get("noche") != hoy:
        datos["recalculo_total"] = _paso("recalculo_total", mercado.recalcular, None)
        estado["noche"] = hoy
    if ahora.hour == 4 and ahora.minute >= 30 and estado.get("externos") != hoy:
        from . import externos
        datos["externos"] = _paso("externos", externos.actualizar_externos, None)
        estado["externos"] = hoy

    datos["puntuadas"] = _paso("oportunidades", oportunidades.puntuar_pendientes)
    latido("motor", **{k: v for k, v in datos.items() if v is not None})
    return estado


def main(_args=None) -> None:
    estado: dict = {}
    while True:
        inicio = time.monotonic()
        try:
            estado = vuelta(estado)
        except Exception as e:  # noqa: BLE001
            fallo("motor", e)
        time.sleep(max(10, 120 - (time.monotonic() - inicio)))
