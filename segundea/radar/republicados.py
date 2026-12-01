"""Republicados: el vendedor borra el anuncio y lo vuelve a subir. El viejo NO es una venta."""
from ..db import conn
from .datos import historial
from .reglas import VENTANA, motivo_republicado

CAMPOS = "id, vendedor_id, titulo, precio, foto_hash, publicado_en, primera_vez, ultima_vez, fin_en, estado"


def _mejor(pares):
    pares = [(m, p, f) for f, (m, p) in pares]
    return max(pares, key=lambda x: x[1]) if pares else None


def enlazar(c, viejo_id: str, nuevo_id: str, motivo: str) -> None:
    c.execute("update anuncios set estado='republicado', proxima_revision=null where id=%s", (viejo_id,))
    c.execute("update anuncios set republicado_de=%s where id=%s", (viejo_id, nuevo_id))
    historial(c, viejo_id, "republicado", {"estado": "desaparecido"}, {"nuevo": nuevo_id, "motivo": motivo})
    # si el módulo de mercado ya lo había contado como venta, se quita (no fue venta)
    c.execute("delete from ventas where anuncio_id=%s and not propia", (viejo_id,))


def por_nuevo(anuncio_id: str) -> str | None:
    """Anuncio nuevo (con foto_hash ya calculado): ¿republica a uno desaparecido del mismo vendedor?"""
    with conn() as c:
        n = c.execute(f"select {CAMPOS}, republicado_de from anuncios where id=%s", (anuncio_id,)).fetchone()
        if not n or not n["vendedor_id"] or n["republicado_de"]:
            return None
        cands = c.execute(f"""select {CAMPOS} from anuncios v
                 where v.vendedor_id=%s and v.id<>%s and v.estado='desaparecido' and v.fin_en > now() - %s
                   and not exists (select 1 from anuncios x where x.republicado_de=v.id)""",
                          (n["vendedor_id"], anuncio_id, VENTANA)).fetchall()
        m = _mejor([(v, r) for v in cands if (r := motivo_republicado(v, n))])
        if m:
            enlazar(c, m[2]["id"], anuncio_id, m[0])
            return m[2]["id"]
    return None


def por_viejo(anuncio_id: str) -> str | None:
    """Anuncio que acaba de desaparecer: ¿hay uno posterior del mismo vendedor que lo republica?"""
    with conn() as c:
        v = c.execute(f"select {CAMPOS} from anuncios where id=%s", (anuncio_id,)).fetchone()
        if not v or not v["vendedor_id"] or v["estado"] != "desaparecido":
            return None
        cands = c.execute(f"""select {CAMPOS} from anuncios n
                 where n.vendedor_id=%s and n.id<>%s and n.estado in ('activo','reservado')
                   and n.republicado_de is null and n.primera_vez > now() - %s""",
                          (v["vendedor_id"], anuncio_id, VENTANA)).fetchall()
        m = _mejor([(n, r) for n in cands if (r := motivo_republicado(v, n))])
        if m:
            enlazar(c, anuncio_id, m[2]["id"], m[0])
            return m[2]["id"]
    return None
