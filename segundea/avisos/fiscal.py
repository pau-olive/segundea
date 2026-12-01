"""Avisos de contabilidad (Ampliación 9/11 b), un aviso por caso y sin repetir (datos.caso):

  plazo:<anio>T<t>                  10 días antes del fin de plazo del trimestre (303 y 130):
                                    1T → 20 abr · 2T → 20 jul · 3T → 20 oct · 4T → 30 ene del año siguiente.
                                    Con el importe orientativo si existe segundea.contabilidad; si no, solo recordatorio.
  dac7:<anio>:<plataforma>:<umbral>:<pct>   al llegar al 80 % (y al 100 %) de 30 ventas o 2.000 € por plataforma y año.

Todo es orientativo: lo revisa el gestor.
"""
import json
import logging
from datetime import date, timedelta

from ..db import conn
from .comun import MADRID, ahora_madrid, euros

log = logging.getLogger("segundea.avisos")
DIAS_ANTES = 10
DAC7_VENTAS = 30
DAC7_IMPORTE = 2000
DAC7_AVISOS = (0.8, 1.0)


def plazo_de(anio: int, t: int) -> date:
    return date(anio + 1, 1, 30) if t == 4 else date(anio, 3 * t + 1, 20)


def trimestre_pendiente(hoy: date) -> tuple[int, int, date] | None:
    """El trimestre cuyo plazo vence en los próximos DIAS_ANTES días (incluido hoy)."""
    for anio, t in ((hoy.year - 1, 4), (hoy.year, 1), (hoy.year, 2), (hoy.year, 3)):
        p = plazo_de(anio, t)
        if p - timedelta(days=DIAS_ANTES) <= hoy <= p:
            return anio, t, p
    return None


def _encolar(c, caso: str, titulo: str, cuerpo: str, **datos) -> bool:
    r = c.execute("""insert into avisos(tipo, titulo, cuerpo, datos)
                     select 'contabilidad', %s, %s, %s::jsonb
                      where not exists (select 1 from avisos where tipo='contabilidad' and datos->>'caso' = %s)
                     returning id""", (titulo, cuerpo, json.dumps({"caso": caso, **datos}, default=str), caso)).fetchone()
    return bool(r)


def _importes(anio: int, t: int) -> dict | None:
    """Importes orientativos de segundea.contabilidad (lo escribe el agente de la API). None si no hay."""
    try:
        from .. import contabilidad
    except ImportError:
        return None
    fn = getattr(contabilidad, "trimestre", None) or getattr(contabilidad, "resumen_trimestre", None)
    if fn is None:
        return None
    try:
        r = fn(anio, t)
        return {"m303": float(r["m303"]["resultado"]), "m130": float(r["m130"]["pago"])}
    except Exception as e:                                   # noqa: BLE001 — sin importe, solo recordatorio
        log.warning("contabilidad.trimestre(%s, %s) falló: %s", anio, t, e)
        return None


def aviso_plazo(c, hoy: date) -> bool:
    tp = trimestre_pendiente(hoy)
    if not tp:
        return False
    anio, t, plazo = tp
    caso = f"plazo:{anio}T{t}"
    if c.execute("select 1 from avisos where tipo='contabilidad' and datos->>'caso'=%s", (caso,)).fetchone():
        return False
    quedan = (plazo - hoy).days
    imp = _importes(anio, t)
    cuerpo = f"El {plazo.day}/{plazo.month} acaba el plazo del {t}T {anio}: modelos 303 (IVA REBU) y 130 (IRPF)."
    if imp:
        cuerpo += (f"\nOrientativo: 303 → {euros(imp['m303'])} · 130 → {euros(imp['m130'])}."
                   "\nRevísalo con el gestor (Contabilidad → exportar).")
    else:
        cuerpo += "\nPrepara el libro y los justificantes para el gestor."
    dias = "hoy" if quedan == 0 else ("mañana" if quedan == 1 else f"en {quedan} días")
    return _encolar(c, caso, f"Impuestos del {t}T {anio}: el plazo acaba {dias}", cuerpo,
                    anio=anio, t=t, plazo=plazo.isoformat(), **(imp or {}))


def dac7_por_plataforma(anio: int) -> dict[str, dict]:
    """{plataforma: {"ventas": n, "importe": €}} del año. Usa segundea.contabilidad.dac7 si existe."""
    try:
        from .. import contabilidad
        r = contabilidad.dac7(anio)
        filas = r.items() if isinstance(r, dict) else [(x["plataforma"], x) for x in r]
        return {p: {"ventas": int(x["ventas"]), "importe": float(x["importe"])} for p, x in filas}
    except Exception:                                        # noqa: BLE001 — módulo ausente o con otra forma
        pass
    ini = date(anio, 1, 1)
    with conn() as c:
        filas = c.execute("""
            select coalesce(plataformas -> -1 ->> 'plataforma', 'wallapop') as plataforma,
                   count(*) ventas, coalesce(sum(precio_venta), 0) importe
              from stock
             where estado = 'vendido' and precio_venta is not null
               and vendido_en >= %s and vendido_en < %s
             group by 1""", (ini, date(anio + 1, 1, 1))).fetchall()
    return {f["plataforma"]: {"ventas": int(f["ventas"]), "importe": float(f["importe"])} for f in filas}


def avisos_dac7(c, anio: int) -> int:
    creados = 0
    for plat, d in dac7_por_plataforma(anio).items():
        for umbral, valor, limite, texto in (("ventas", d["ventas"], DAC7_VENTAS, f"{d['ventas']} ventas"),
                                            ("importe", d["importe"], DAC7_IMPORTE, euros(d["importe"]))):
            for pct in DAC7_AVISOS:
                if valor < pct * limite:
                    continue
                if pct < 1 and valor >= limite:
                    continue                                 # ya pasó el 100 %: basta con ese aviso
                lim = f"{limite} ventas" if umbral == "ventas" else euros(limite)
                if pct >= 1:
                    titulo = f"DAC7: {plat.capitalize()} informará de tus ventas de {anio}"
                    cuerpo = (f"Llevas {texto} en {plat} este año (umbral {lim}). La plataforma enviará tus datos "
                              "a Hacienda: que el libro cuadre con lo que declaras.")
                else:
                    titulo = f"DAC7: {plat.capitalize()} al {round(valor / limite * 100)} % del umbral"
                    cuerpo = (f"Llevas {texto} en {plat} este año; al llegar a {lim} la plataforma informa "
                              "a Hacienda (DAC7). Ten el libro al día.")
                caso = f"dac7:{anio}:{plat}:{umbral}:{int(pct * 100)}"
                creados += _encolar(c, caso, titulo, cuerpo, anio=anio, plataforma=plat, umbral=umbral,
                                    valor=valor, limite=limite)
    return creados


def crear_avisos_fiscales(ahora=None) -> int:
    """Encola los avisos de plazos trimestrales y DAC7 que falten. Devuelve cuántos ha creado."""
    hoy = (ahora or ahora_madrid()).astimezone(MADRID).date()
    with conn() as c:
        n = int(aviso_plazo(c, hoy))
        n += avisos_dac7(c, hoy.year)
    return n
