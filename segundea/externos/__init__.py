"""Precios de contraste fuera de Wallapop → tabla `externos`.

    actualizar_externos(ficha_id=None) -> int      # nº de filas nuevas guardadas
    python -m segundea.externos [ficha_id] [--ebay]   # a mano (--ebay: probar eBay aunque esté desactivado)

Fuentes:
  - 'backmarket'   precio de reacondicionado por capacidad y estado (techo). Solo móviles con guía de precios.
  - 'ebay_vendido' anuncios vendidos de ebay.es. DESACTIVADA: eBay bloquea (403 Akamai), ver ebay.py.

Sin `ficha_id`: fichas con oportunidad abierta o con más anuncios activos (hasta `externos_max_fichas`),
y cada fuente como mucho una vez al día por ficha. Con `ficha_id`: solo esa, aunque ya se mirara hoy.
Un bloqueo (403/429/captcha) frena esa fuente en el limitador y se sigue con las demás; un error en una
ficha se registra en salud y se pasa a la siguiente. Nunca lanza.
"""
import json
import re
import sys
from ..db import conn, ajuste
from ..limitador import Pausado
from .. import salud
from .comun import Bloqueado
from .emparejar import asignar
from . import backmarket, ebay

COMPONENTE = "externos"
# Anuncios de eBay que no sirven de comparable (reglas de negocio: nada muy roto)
_ROTOS = re.compile(r"para piezas|no funciona|no enciende|averiad|rot[oa]s?\b|defectuos|bloquead|icloud|"
                    r"solo caja|caja vac[ií]a|sin consola|for parts|broken", re.I)


def _fichas(ficha_id: int | None, limite: int) -> list[dict]:
    with conn() as c:
        if ficha_id is not None:
            return c.execute("select * from fichas where id=%s", (ficha_id,)).fetchall()
        return c.execute("""
            select f.*, count(distinct a.id) filter (where a.estado = 'activo') as activos,
                        count(distinct o.anuncio_id) as abiertas
            from fichas f
            join anuncios a on a.ficha_id = f.id
            left join oportunidades o on o.anuncio_id = a.id and o.estado in ('nueva','vista','negociando')
            group by f.id
            having count(distinct o.anuncio_id) > 0 or count(distinct a.id) filter (where a.estado = 'activo') > 0
            order by (count(distinct o.anuncio_id) > 0) desc, activos desc
            limit %s""", (limite,)).fetchall()


def _mirada_hoy(ficha_id: int, fuente: str) -> bool:
    with conn() as c:
        return c.execute("select 1 from externos where ficha_id=%s and fuente=%s and visto_en > now() - interval '20 hours' limit 1",
                         (ficha_id, fuente)).fetchone() is not None


def _guardar(fuente: str, filas: list[dict]) -> int:
    """Inserta filas ya emparejadas. eBay: no repite una url ya guardada."""
    n = 0
    with conn() as c:
        for f in filas:
            if fuente == "ebay_vendido" and f.get("url") and c.execute(
                    "select 1 from externos where fuente=%s and url=%s", (fuente, f["url"])).fetchone():
                continue
            c.execute("""insert into externos (fuente, ficha_id, grado, titulo, precio, vendido, fecha, url, raw)
                         values (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
                      (fuente, f["ficha_id"], f.get("grado"), f["titulo"], f["precio"], f.get("vendido"),
                       f.get("fecha"), f.get("url"), json.dumps(f.get("raw") or {}, default=str, ensure_ascii=False)))
            n += 1
    return n


def _backmarket(ficha: dict, hechas: dict) -> int:
    """Una guía cubre varias fichas (capacidades): se baja una vez por vuelta (`hechas`)."""
    s = backmarket.guia_para(ficha, backmarket.guias())
    if not s or s in hechas:
        return 0
    filas = backmarket.buscar(ficha)
    hechas[s] = len(filas)
    salida = []
    for f in filas:
        e = asignar(f["titulo"], ficha.get("nicho"), ficha_preferida=ficha["id"])
        if not e["ficha_id"]:
            continue    # capacidad sin ficha en nuestra base
        salida.append({**f, "ficha_id": e["ficha_id"], "grado": f["grado"], "vendido": False, "fecha": None,
                       "raw": {"estado": f["estado"], "capacidad": f["capacidad"], "guia": s, "emparejado": e["por"]}})
    return _guardar("backmarket", salida)


def _ebay(ficha: dict) -> int:
    salida = []
    for f in ebay.buscar(ficha):
        if _ROTOS.search(f["titulo"]):
            continue
        e = asignar(f["titulo"], ficha.get("nicho"), ficha_preferida=ficha["id"])
        if not e["ficha_id"] or e.get("problemas"):
            continue
        salida.append({**f, "ficha_id": e["ficha_id"], "grado": e.get("grado"), "vendido": True,
                       "raw": {"item_id": f["item_id"], "emparejado": e["por"], "conf": e["conf"]}})
    return _guardar("ebay_vendido", salida)


def actualizar_externos(ficha_id: int | None = None, forzar_ebay: bool = False) -> int:
    total = 0
    try:
        activas = {"backmarket": bool(ajuste("externos_backmarket_activo", True)),
                   "ebay_vendido": forzar_ebay or bool(ajuste("externos_ebay_activo", False))}
        fichas = _fichas(ficha_id, int(ajuste("externos_max_fichas", 30)))
    except Exception as e:
        salud.fallo(COMPONENTE, e)
        return 0
    guias_hechas: dict = {}
    por_fuente = {"backmarket": 0, "ebay_vendido": 0}
    for ficha in fichas:
        for fuente, fn in (("backmarket", lambda f: _backmarket(f, guias_hechas)), ("ebay_vendido", _ebay)):
            if not activas[fuente]:
                continue
            if ficha_id is None and _mirada_hoy(ficha["id"], fuente):
                continue
            try:
                n = fn(ficha)
                por_fuente[fuente] += n
                total += n
                print(f"  {fuente:13} ficha {ficha['id']} ({ficha['nombre']}): {n} nuevas")
            except (Bloqueado, Pausado) as e:
                activas[fuente] = False          # sin esa fuente el resto de la vuelta
                salud.fallo(COMPONENTE, f"{fuente}: {e}")
                print(f"  {fuente}: parada en esta vuelta → {e}")
            except Exception as e:               # error puntual de una ficha: registrar y seguir
                salud.fallo(COMPONENTE, e)
                print(f"  {fuente} ficha {ficha['id']}: error {e!r}")
    try:
        salud.latido(COMPONENTE, fichas=len(fichas), nuevas=total, **por_fuente)
    except Exception:
        pass
    return total


def main(args: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if args is None else args)
    forzar = "--ebay" in args
    resto = [a for a in args if not a.startswith("--")]
    ficha_id = int(resto[0]) if resto else None
    n = actualizar_externos(ficha_id, forzar_ebay=forzar)
    print(f"externos: {n} filas nuevas")
