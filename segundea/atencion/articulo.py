"""Datos reales del artículo que vendemos (stock + anuncio de compra + nuestro anuncio + ficha) y su suelo."""
import logging

log = logging.getLogger("segundea.atencion")

GRADOS = {
    "A": ["está como nuevo, sin marcas", "está impecable, como nuevo", "está como recién sacado de la caja"],
    "B": ["está muy bien, con alguna marca mínima de uso", "está en muy buen estado, apenas tiene marcas de uso",
          "muy buen estado, solo algún detalle mínimo de uso"],
    "C": ["está en buen estado, con señales de uso normales", "buen estado, se nota que se ha usado pero está bien",
          "tiene marcas de uso normales, nada que afecte"],
    "D": ["tiene bastantes marcas de uso, pero funciona bien", "estéticamente tiene desgaste, pero funciona"],
}
PROBLEMA_TEXTO = {"drift": "un poco de drift en un joystick", "joycon_drift": "algo de drift en los Joy-Con",
                  "ruido": "el ventilador hace algo de ruido",
                  "completo": "puede faltar alguna pieza", "pantalla_rota": "la pantalla tiene daños"}
GRAVES = {"no_enciende", "para_piezas", "icloud", "mojado", "sin_probar", "pantalla_rota", "averia"}
ACCESORIOS = {"funda": "funda", "estuche": "estuche", "cargador": "cargador", "cable": "cable",
              "protector": "protector de pantalla", "dock": "dock", "auriculares": "auriculares",
              "tarjeta_sd": "tarjeta microSD", "volante": "volante", "grips": "grips", "correas": "correas",
              "pencil": "Pencil", "teclado": "teclado", "base_carga": "base de carga", "camara": "cámara"}


def _f(v):
    return float(v) if v is not None else None


def cargar(c, stock_id: int) -> dict | None:
    """El artículo con todo lo que el bot puede contar. Nuestro anuncio (si el radar lo sigue) manda sobre
    el anuncio de compra para extras/descripción."""
    s = c.execute("""
        select s.*, f.nombre as ficha_nombre, f.nicho as ficha_nicho, f.atributos as ficha_atributos,
               a.nicho as anuncio_nicho, a.extras as extras_compra, a.problemas as problemas_compra
          from stock s left join fichas f on f.id = s.ficha_id left join anuncios a on a.id = s.anuncio_id
         where s.id = %s""", (stock_id,)).fetchone()
    if not s:
        return None
    propio = None
    for p in reversed(s["plataformas"] or []):
        if p.get("item_id"):
            propio = c.execute("select extras, problemas, descripcion, titulo, precio from anuncios where id = %s",
                               (f"{p.get('plataforma') or 'wallapop'}:{p['item_id']}",)).fetchone()
            if propio:
                break
    extras = dict(s["extras_compra"] or {})
    if propio and propio["extras"]:
        extras.update(propio["extras"])
    problemas = list((propio or {}).get("problemas") or s["problemas_compra"] or [])
    if s["arreglo_id"]:          # lo arreglado ya no es un problema
        problemas = [p for p in problemas if p not in ("drift", "joycon_drift", "ruido", "averia", "completo")]
    publicado = _f(s["precio_publicado"])
    if publicado is None:
        publicado = next((_f(p.get("precio")) for p in reversed(s["plataformas"] or []) if p.get("precio")), None)
    return {"stock_id": s["id"], "titulo": s["ficha_nombre"] or s["titulo"], "titulo_stock": s["titulo"],
            "nicho": s["ficha_nicho"] or s["anuncio_nicho"], "grado": s["grado"], "estado_stock": s["estado"],
            "extras": extras, "problemas": problemas, "arreglo_id": s["arreglo_id"], "publicado": publicado,
            "precio_compra": _f(s["precio_compra"]), "coste_envio": _f(s["coste_envio"]) or 0.0,
            "coste_arreglo": _f(s["coste_arreglo"]) or 0.0, "notas": s["notas"], "ficha_id": s["ficha_id"],
            "atributos": s["ficha_atributos"] or {}}


def subnicho(art: dict) -> str | None:
    """Subnicho de `ajustes.margenes` (mandos, tablets, lego_precintado) a partir de la ficha."""
    nombre = (art.get("titulo") or "").lower()
    nicho = art.get("nicho")
    if nicho == "consolas" and any(x in nombre for x in ("mando", "dualsense", "dualshock", "joy-con", "joycon", "pro controller")):
        return "mandos"
    if nicho == "moviles" and any(x in nombre for x in ("ipad", "tab ", "tablet", "galaxy tab")):
        return "tablets"
    if nicho == "lego" and art.get("grado") == "A" and (art.get("extras") or {}).get("montado") is False:
        return "lego_precintado"
    return None


def neto_min(c, art: dict) -> float:
    r = c.execute("select clave, valor from ajustes where clave in ('margenes','beneficio_min')").fetchall()
    aj = {x["clave"]: x["valor"] for x in r}
    margenes = aj.get("margenes") if isinstance(aj.get("margenes"), dict) else {}
    for clave in (subnicho(art), art.get("nicho"), "_defecto"):
        if clave and isinstance(margenes.get(clave), dict) and margenes[clave].get("neto_min") is not None:
            return float(margenes[clave]["neto_min"])
    try:
        return float(aj.get("beneficio_min", 30))
    except (TypeError, ValueError):
        return 30.0


def suelo(c, art: dict) -> tuple[float, str]:
    """(precio mínimo aceptable, de dónde sale). Primero el de oportunidades (contrato); si no existe,
    compra + envío + arreglo + neto_min del nicho."""
    try:
        from ..oportunidades import precio_minimo_venta      # lo escribe el agente de oportunidades
        v = precio_minimo_venta(art["stock_id"])
        if isinstance(v, dict):
            v = v.get("precio") or v.get("minimo")
        if v is not None and float(v) > 0:
            return float(v), "oportunidades"
    except ImportError:
        pass
    except Exception:  # noqa: BLE001 — su fallo no puede dejar a nadie sin respuesta
        log.exception("precio_minimo_venta(%s) falló; uso el cálculo propio", art["stock_id"])
    coste = (art["precio_compra"] or 0) + art["coste_envio"] + art["coste_arreglo"]
    return round(coste + neto_min(c, art), 2), "coste+neto_min"
