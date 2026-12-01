"""Detalle y seguimiento de anuncios: precio, reservado, vendido, contadores, 404 → desaparecido."""
import io
import json
from datetime import datetime, timedelta, timezone

from ..db import conn
from . import republicados, wallapop
from .busqueda import _insertar
from .datos import con_oportunidad, de_detalle, historial, proxima
from .reglas import SEGUIDOS, transiciones

RECHEQUEO_DESAPARECIDO = timedelta(hours=24)   # un 404 se vuelve a mirar una vez al día siguiente
# Recién publicado, el detalle puede dar 404 unos minutos aunque el anuncio exista (visto el 8/11):
# si aún no tiene detalle y es joven, no se marca desaparecido; se reintenta más tarde.
GRACIA_NUEVO = timedelta(hours=2)
REINTENTO_NUEVO = timedelta(minutes=20)
FILA = """id, item_id, estado, precio, titulo, descripcion, imagenes, foto_hash, publicado_en, normalizado_en,
          ficha_id, ultima_revision, proxima_revision, favoritos, conversaciones, vendedor_id, republicado_de"""


def _aid(anuncio_id: str) -> str:
    return anuncio_id if ":" in anuncio_id else "wallapop:" + anuncio_id


def calcular_foto_hash(url: str) -> str | None:
    """Hash perceptual (phash 64 bits, hex) de la miniatura W320 de la foto."""
    import imagehash
    from PIL import Image
    pequena = url.replace("W640", "W320").replace("W800", "W320").replace("W1024", "W320")
    datos = wallapop.bajar_imagen(pequena)
    if not datos:
        return None
    try:
        return str(imagehash.phash(Image.open(io.BytesIO(datos)).convert("RGB")))
    except Exception:
        return None


def _fila(c, aid: str):
    return c.execute(f"select {FILA} from anuncios where id=%s", (aid,)).fetchone()


ESTADOS_OPORTUNIDAD_VIVA = ("nueva", "vista")


def caducar_oportunidad(c, aid: str) -> int:
    """El anuncio ya no se puede comprar (vendido, borrado, desaparecido): su oportunidad visible caduca al
    momento, sin esperar a la pasada del motor. Las que Pau ya tocó (negociando, aprobada…) no se tocan."""
    return c.execute("""update oportunidades set estado='caducada', calculada_en=now()
                         where anuncio_id=%s and estado = any(%s)""", (aid, list(ESTADOS_OPORTUNIDAD_VIVA))).rowcount


def _desaparecer(aid: str) -> int:
    with conn() as c:
        f = c.execute(f"select {FILA} from anuncios where id=%s for update", (aid,)).fetchone()
        if f is None:
            return 0
        joven = c.execute("select primera_vez > now() - %s as j from anuncios where id=%s",
                          (GRACIA_NUEVO, aid)).fetchone()["j"]
        if f["ultima_revision"] is None and joven and f["estado"] in ("activo", "reservado"):
            c.execute("update anuncios set proxima_revision=now() + %s where id=%s", (REINTENTO_NUEVO, aid))
            return 0
        if f["estado"] in ("activo", "reservado"):
            c.execute("""update anuncios set estado='desaparecido', fin_en=now(), ultima_revision=now(),
                           proxima_revision=now() + %s where id=%s""", (RECHEQUEO_DESAPARECIDO, aid))
            historial(c, aid, "desaparecido", {"estado": f["estado"], "precio": float(f["precio"])}, None)
            caducar_oportunidad(c, aid)
            cambio = 1
        else:   # segundo 404 (o descartado/vendido): ya no se sigue
            c.execute("""update anuncios set ultima_revision=now(), proxima_revision=null,
                           fin_en=coalesce(fin_en, now()) where id=%s""", (aid,))
            caducar_oportunidad(c, aid)
            cambio = 0
    if cambio:
        republicados.por_viejo(aid)
    return cambio


def _guardar_detalle(aid: str, det: dict, d: dict) -> int:
    ahora = datetime.now(timezone.utc)
    with conn() as c:
        f = c.execute(f"select {FILA} from anuncios where id=%s for update", (aid,)).fetchone()
        precio = det["precio"] if det["precio"] is not None else float(f["precio"])
        estado, eventos = transiciones(f["estado"], f["precio"], precio, det["reservado"], det["vendido"])
        if (f["favoritos"] is not None or f["conversaciones"] is not None) and \
                (f["favoritos"], f["conversaciones"]) != (det["favoritos"], det["conversaciones"]):
            eventos.append(("contadores", {"favoritos": f["favoritos"], "conversaciones": f["conversaciones"]},
                            {"favoritos": det["favoritos"], "conversaciones": det["conversaciones"],
                             "vistas": det["vistas"]}))
        for tipo, antes, despues in eventos:
            historial(c, aid, tipo, antes, despues)
        oport = aid in con_oportunidad(c, [aid])
        prox = None if estado in ("vendido", "descartado") else proxima(f, ahora, oport, estado)
        titulo = det["titulo"] or f["titulo"]
        desc = det["descripcion"] if det["descripcion"] is not None else f["descripcion"]
        texto_cambia = titulo != f["titulo"] or (desc or "") != (f["descripcion"] or "")
        imagenes = det["imagenes"] or f["imagenes"] or []
        foto_cambia = (imagenes or [None])[0] != (f["imagenes"] or [None])[0]
        resumen = {k: v for k, v in d.items() if k not in ("images", "description", "taxonomy")}
        c.execute("""update anuncios set precio=%s, estado=%s, condicion=coalesce(%s, condicion), vistas=%s,
                       favoritos=%s, conversaciones=%s, atributos=%s::jsonb, envio=coalesce(%s, envio),
                       modificado_en=coalesce(%s, modificado_en), titulo=%s, descripcion=%s, imagenes=%s::jsonb,
                       vendedor_id=coalesce(vendedor_id, %s), ultima_revision=now(), proxima_revision=%s,
                       ultima_vez = case when %s='vendido' then ultima_vez else now() end,
                       fin_en = case when %s='vendido' then coalesce(fin_en, now())
                                     when %s in ('activo','reservado') then null else fin_en end,
                       normalizado_en = case when %s then null else normalizado_en end,
                       foto_hash = case when %s then null else foto_hash end,
                       raw = coalesce(raw,'{}'::jsonb) || jsonb_build_object('detalle', %s::jsonb)
                     where id=%s""",
                  (precio, estado, det["condicion"], det["vistas"], det["favoritos"], det["conversaciones"],
                   json.dumps(det["atributos"]), det["envio"], det["modificado_en"], titulo, desc,
                   json.dumps(imagenes), det["vendedor_id"], prox, estado, estado, estado, texto_cambia,
                   foto_cambia, json.dumps(resumen, default=str), aid))
        if estado not in ("activo", "reservado"):     # vendido (o descartado): fuera de la lista ya
            caducar_oportunidad(c, aid)
        if f["estado"] == "republicado" and estado in ("activo", "reservado"):
            c.execute("update anuncios set republicado_de=null where republicado_de=%s", (aid,))
        necesita_hash = imagenes and (f["foto_hash"] is None or foto_cambia)
        era_nuevo = f["ultima_revision"] is None
    if necesita_hash:
        h = calcular_foto_hash(imagenes[0])
        if h:
            with conn() as c:
                c.execute("update anuncios set foto_hash=%s where id=%s", (h, aid))
    if era_nuevo and estado in ("activo", "reservado"):
        republicados.por_nuevo(aid)
    return len([e for e in eventos if e[0] != "contadores"])


def revisar_uno(anuncio_id: str, intentos: int = 3) -> dict:
    """Pide el detalle y lo aplica. {"existe": bool, "cambios": n, "detalle": dict|None}.
    `intentos=1` para quien no puede esperar reintentos (la API al abrir una oportunidad)."""
    aid = _aid(anuncio_id)
    item_id = aid.split(":", 1)[1]
    try:
        d = wallapop.pedir(f"/items/{item_id}", intentos=intentos)
    except wallapop.NoExiste:
        return {"existe": False, "cambios": _desaparecer(aid), "detalle": None}
    det = de_detalle(d)
    with conn() as c:
        if _fila(c, aid) is None:      # anuncio que no conocíamos: se da de alta con el detalle
            alta = dict(det, item_id=item_id, moneda="EUR", region=None, publicado_en=None,
                        titulo=det["titulo"] or "", precio=det["precio"] or 0)
            _insertar(c, alta, None, None, {"detalle_inicial": True})
    cambios = _guardar_detalle(aid, det, d)
    return {"existe": True, "cambios": cambios, "detalle": det}


def detalle(anuncio_id: str) -> dict | None:
    """Baja y guarda el detalle (condición, contadores, atributos). None si ya no existe (404)."""
    return revisar_uno(anuncio_id)["detalle"]


def revisar(anuncio_ids: list[str]) -> dict:
    """Vuelve a mirar esos anuncios. Frenado/Pausado se propagan (el que llama decide esperar)."""
    revisados = cambios = errores = 0
    for aid in anuncio_ids:
        try:
            r = revisar_uno(aid)
        except (wallapop.Frenado,):
            raise
        except wallapop.ErrorWallapop:
            errores += 1
            continue
        revisados += 1
        cambios += r["cambios"]
    return {"revisados": revisados, "cambios": cambios, "errores": errores}


# ───────────── Colas ─────────────
def pendientes_detalle(limite: int, recientes: bool | None = None) -> list[str]:
    """Anuncios vivos sin detalle todavía, los más recientes primero.
    recientes=True: solo los dados de alta en la última hora; False: solo los anteriores."""
    filtro = {True: "and primera_vez > now() - interval '1 hour'",
              False: "and primera_vez <= now() - interval '1 hour'", None: ""}[recientes]
    with conn() as c:
        return [f["id"] for f in c.execute(
            f"""select id from anuncios where plataforma='wallapop' and estado in ('activo','reservado')
                      and ultima_revision is null and (proxima_revision is null or proxima_revision <= now()) {filtro}
                      order by primera_vez desc, publicado_en desc nulls last
                      limit %s""", (limite,)).fetchall()]


_VENCIDOS = """
    from anuncios a
    where a.plataforma='wallapop' and a.estado = any(%s) and a.ultima_revision is not null
      and a.proxima_revision <= now()"""


def vencidos(limite: int) -> list[str]:
    """Anuncios a revisar ya: primero los que tienen oportunidad/negociación, luego los más atrasados."""
    with conn() as c:
        return [f["id"] for f in c.execute(f"""
            select a.id {_VENCIDOS}
            order by (exists (select 1 from oportunidades o where o.anuncio_id=a.id
                                and o.estado in ('nueva','vista','negociando','aprobada'))
                      or exists (select 1 from negociaciones n where n.anuncio_id=a.id
                                and n.estado not in ('cerrada','perdida','cancelada'))) desc,
                     a.proxima_revision
            limit %s""", (list(SEGUIDOS), limite)).fetchall()]


def contar_colas() -> dict:
    with conn() as c:
        v = c.execute(f"select count(*) n {_VENCIDOS}", (list(SEGUIDOS),)).fetchone()["n"]
        p = c.execute("""select count(*) n from anuncios where plataforma='wallapop'
                           and estado in ('activo','reservado') and ultima_revision is null""").fetchone()["n"]
        s = c.execute("select count(*) n from anuncios where plataforma='wallapop' and estado = any(%s)",
                      (list(SEGUIDOS),)).fetchone()["n"]
    return {"vencidos": v, "sin_detalle": p, "seguidos": s}
