"""GET /api/cuentas?mes=AAAA-MM: ingresos, costes, IVA REBU y beneficio real frente al estimado,
por nicho y por mes, sacado de `stock` (solo lo vendido; las compras del mes van en `invertido`)."""
import datetime as dt

from fastapi import APIRouter, Query

from ...db import conn
from ..comun import ok, mes_madrid, mas_meses

router = APIRouter()

IVA_REBU = 21 / 121
MESES_SERIE = 12


def _iva_activo(c) -> bool:
    r = c.execute("select valor from ajustes where clave='iva_rebu'").fetchone()
    return True if r is None else bool(r["valor"])


def _num(x) -> float:
    return float(x) if x is not None else 0.0


def cuentas_venta(fila: dict, iva: bool) -> dict:
    """Cuentas de una pieza vendida: ingresos, costes, IVA REBU (21/121 del margen positivo) y beneficio."""
    ingresos = _num(fila["precio_venta"])
    compra = _num(fila["precio_compra"])
    costes = compra + _num(fila["coste_envio"]) + _num(fila["coste_arreglo"]) + _num(fila["comision"]) \
        + _num(fila["envio_venta"])
    iva_rebu = IVA_REBU * max(0.0, ingresos - compra) if iva else 0.0
    return {"ingresos": ingresos, "costes": costes, "iva_rebu": iva_rebu, "beneficio": ingresos - costes - iva_rebu}


def _vacio() -> dict:
    return {"vendidos": 0, "ingresos": 0.0, "costes": 0.0, "iva_rebu": 0.0, "beneficio": 0.0,
            "beneficio_estimado": 0.0, "_real_con_estimado": 0.0, "_con_estimado": 0}


def _sumar(acc: dict, cv: dict, estimado) -> None:
    acc["vendidos"] += 1
    for k in ("ingresos", "costes", "iva_rebu", "beneficio"):
        acc[k] += cv[k]
    if estimado is not None:
        acc["beneficio_estimado"] += float(estimado)
        acc["_real_con_estimado"] += cv["beneficio"]
        acc["_con_estimado"] += 1


def _cerrar(acc: dict) -> dict:
    """Redondea y calcula el acierto: beneficio real / estimado (solo piezas que tenían estimación)."""
    est = acc["beneficio_estimado"]
    acierto = round(100 * acc["_real_con_estimado"] / est, 1) if acc["_con_estimado"] and est > 0 else None
    fuera = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in acc.items() if not k.startswith("_")}
    fuera["acierto_pct"] = acierto
    return fuera


def _vendidos(c, desde: dt.date, hasta: dt.date) -> list[dict]:
    return c.execute("""
        select s.precio_venta, s.precio_compra, s.coste_envio, s.coste_arreglo, s.comision, s.envio_venta,
               s.beneficio_estimado, coalesce(f.nicho, a.nicho, 'sin_nicho') as nicho,
               to_char(s.vendido_en at time zone 'Europe/Madrid', 'YYYY-MM') as mes
        from stock s left join fichas f on f.id = s.ficha_id left join anuncios a on a.id = s.anuncio_id
        where s.estado = 'vendido' and s.precio_venta is not null and s.vendido_en is not null
          and s.vendido_en >= (%s::date)::timestamp at time zone 'Europe/Madrid'
          and s.vendido_en <  (%s::date)::timestamp at time zone 'Europe/Madrid'""", (desde, hasta)).fetchall()


def invertido_por_mes(c, desde: dt.date, hasta: dt.date) -> dict[str, float]:
    """Dinero metido en compras (precio + envío + arreglo) por mes, sin contar devoluciones."""
    filas = c.execute("""
        select to_char(comprado_en at time zone 'Europe/Madrid', 'YYYY-MM') as mes,
               sum(precio_compra + coste_envio + coste_arreglo) as t
        from stock
        where estado <> 'devuelto'
          and comprado_en >= (%s::date)::timestamp at time zone 'Europe/Madrid'
          and comprado_en <  (%s::date)::timestamp at time zone 'Europe/Madrid'
        group by 1""", (desde, hasta)).fetchall()
    return {f["mes"]: float(f["t"]) for f in filas}


def cuentas_mes(c, mes: dt.date) -> dict:
    """Totales de un mes (lo usa también /api/resumen)."""
    iva = _iva_activo(c)
    acc = _vacio()
    for f in _vendidos(c, mes, mas_meses(mes, 1)):
        _sumar(acc, cuentas_venta(f, iva), f["beneficio_estimado"])
    return _cerrar(acc)


@router.get("/api/cuentas")
def cuentas(mes: str | None = Query(None, description="AAAA-MM; por defecto el mes actual")):
    m = mes_madrid(mes)
    desde_serie = mas_meses(m, -(MESES_SERIE - 1))
    fin = mas_meses(m, 1)
    with conn() as c:
        iva = _iva_activo(c)
        filas = _vendidos(c, desde_serie, fin)
        etiqueta = m.strftime("%Y-%m")
        total, nichos = _vacio(), {}
        meses = {mas_meses(desde_serie, i).strftime("%Y-%m"): _vacio() for i in range(MESES_SERIE)}
        for f in filas:
            cv = cuentas_venta(f, iva)
            _sumar(meses[f["mes"]], cv, f["beneficio_estimado"])
            if f["mes"] == etiqueta:
                _sumar(total, cv, f["beneficio_estimado"])
                _sumar(nichos.setdefault(f["nicho"], _vacio()), cv, f["beneficio_estimado"])
        inv = invertido_por_mes(c, desde_serie, fin)
        por_mes = [{"mes": k, **_cerrar(acc), "invertido": round(inv.get(k, 0.0), 2)} for k, acc in meses.items()]
    cuerpo = {"mes": etiqueta, **_cerrar(total), "invertido": round(inv.get(etiqueta, 0.0), 2), "iva_rebu_activo": iva,
              "por_nicho": sorted(({"nicho": n, **_cerrar(a)} for n, a in nichos.items()),
                                  key=lambda x: -x["beneficio"]),
              "por_mes": por_mes}
    return ok(cuerpo)
