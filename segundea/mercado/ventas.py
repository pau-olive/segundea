"""Ventas detectadas: cada anuncio terminado → fila en `ventas` con un peso (probabilidad de venta).

Wallapop casi nunca dice "vendido": un anuncio que desaparece puede ser venta, arrepentimiento o
republicación. El peso resume cuánto nos fiamos de que fuera una venta a ese precio:

  vendido 1,0 · reservado y luego desaparece 0,9 · desaparece tras bajar precio 0,7 ·
  desaparece rápido a precio normal 0,6 · desaparece sin más 0,45 · tras > 60 d sin moverse 0,3 ·
  republicado / precio absurdo / tienda / roto / descartado 0 (no se guarda).

Las ventas propias (`stock` vendido) entran con peso 1 y `propia = true`; para respetar la clave
foránea de `ventas.anuncio_id` se crea un anuncio sintético `propia:<stock_id>` (plataforma 'propia',
estado 'vendido'), que no ve el radar ni el normalizador.

¿Fue venta de verdad? (laboratorio 13/11 sobre 1.100 anuncios terminados reales) Además del motivo:
  - conversaciones: solo el 12 % de los «vendido» tenía 0 chats frente al 74 % de los republicados (que seguro
    NO se vendieron). Con eso se aprende en cada vuelta qué parte de cada motivo son ventas (mezcla) y se ajusta
    el peso de cada anuncio (Bayes: 0 chats ⇒ ×≈0,2 en probabilidades; con chats ⇒ ×≈3).
  - retirada en bloque: el mismo vendedor quita otros anuncios a la vez (±3 h): 1 % de los vendidos, 14 % de
    los desaparecidos (cuentas borradas, timos, limpiezas) ⇒ baja mucho el peso.
  - duplicado: el vendedor sigue vendiendo el mismo artículo (misma foto o mismo título y precio parecido) en
    otro anuncio vivo, vendido o que dura más ⇒ NO fue venta (republicación que el radar no enlazó, o la copia
    sobrante de un anuncio duplicado: dos «iPhone 17 Pro 950 €» del mismo vendedor contaban como dos ventas).
  - cadena de republicaciones: los días en venta cuentan desde el primer anuncio de la cadena (no «rápido»).
  - supuesta muy cara (> 135 % de la mediana de las confirmadas): peso a la mitad (62 % sin chats).
  - fin impreciso (el 404 llega > 12 h después de verlo vivo): se toma el punto medio.

Idempotente: se puede ejecutar cuantas veces se quiera; recalcula y sobrescribe.
"""
from __future__ import annotations

import json
import re
import statistics
from datetime import datetime, timezone

from ..db import ajuste, conn, poner_ajuste
from ..radar.reglas import MAX_HAMMING, VENTANA, distancia_hash, parecido_titulo
from . import config

_ID_WALLAPOP = re.compile(r"[0-9a-z]{10,14}")     # id de usuario de Wallapop (hash de ~12 caracteres)
TERMINADOS = ("vendido", "desaparecido", "republicado", "descartado")
SEGUROS = ("vendido", "propia")          # Wallapop (o nosotros) dice que se vendió: no se toca su peso

# ── ¿Fue venta? (parámetros de este módulo; laboratorio 13/11) ──
HORAS_PRECISO = 12            # los contadores/fin valen si el último vistazo vivo fue ≤ 12 h antes del 404
LR_SIN_CONVERSACIONES = 0.2   # por defecto: P(0 chats | vendido) 0,12 / P(0 chats | republicado) 0,74 ≈ 0,16
LR_CON_CONVERSACIONES = 2.5   # (0,88 / 0,26 ≈ 3,4; prudente)
LR_MIN_SIN, LR_MAX_CON = 0.05, 3.0
LR_BLOQUE = {1: 0.35, 2: 0.1}  # nº de otros anuncios del vendedor retirados a ±HORAS_BLOQUE (≥ 2 ⇒ 0,1)
HORAS_BLOQUE = 3
DUP_HORAS = 6                 # dos copias que desaparecen a ±6 h se cuentan una vez
DUP_MIN_TITULO = 0.95         # sin foto igual, el título debe ser casi idéntico («DualShock Negro/Blanco» no)
SUPUESTA_MAX_FRAC = 1.35      # supuesta por encima del 135 % de la mediana de las confirmadas…
FACTOR_CARA = 0.5             # …pesa la mitad
PESO_MAX_SUPUESTA = 0.95      # una venta no confirmada nunca pesa como una vendida
PESO_MIN = 0.03               # por debajo no se guarda
MIN_APRENDER = 20             # muestras mínimas (con contadores) para aprender
K_APRENDER = 30               # mezcla con el peso por defecto: n / (n + 30)


def _titulo_clave(t: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def _dias(desde, hasta) -> float | None:
    if not desde or not hasta:
        return None
    return max((hasta - desde).total_seconds() / 86400, 0.0)


def clasificar(a: dict, eventos: list[dict], ctx: dict, p: dict, pesos: dict) -> tuple[str, float]:
    """Decide el motivo y el peso BASE de un anuncio terminado. Función pura (para las pruebas).

    `a`: fila del anuncio · `eventos`: su historial ordenado por fecha ·
    `ctx`: {"ref": precio de referencia de la ficha o None, "dias_rapido": umbral,
            "tienda": bool, "republicado": bool, "racimo": bool (cuenta de un racimo de altas recientes),
            "duplicado": bool (el vendedor sigue con el mismo artículo en otro anuncio),
            "inicio": inicio de la cadena de republicaciones, "fin": fin estimado (opcionales)}
    El peso final de las no confirmadas lo ajusta `peso_por_senales` (chats, retirada en bloque).
    """
    def r(motivo):
        return motivo, pesos.get(motivo, 0.0)

    if a["estado"] == "descartado":
        return r("descartado")
    if a.get("problemas"):
        return r("roto")
    if a["estado"] == "republicado" or ctx.get("republicado"):
        return r("republicado")
    precio = float(a["precio"])
    ref = ctx.get("ref")
    if precio < 1 or (ref and (precio < p["absurdo_bajo"] * ref or precio > p["absurdo_alto"] * ref)):
        return r("absurdo")
    if ctx.get("tienda"):
        return r("tienda")
    tipos = [e["tipo"] for e in eventos]
    if a["estado"] == "vendido" or "vendido" in tipos:
        return r("vendido")
    if ctx.get("duplicado"):
        return r("duplicado")   # el mismo artículo sigue a la venta (o ya contó) en otro anuncio: no fue venta
    if ctx.get("racimo"):
        return r("estafa")      # cuenta recién creada en tanda que desaparece sin vender: timo retirado
    reserva = [e for e in eventos if e["tipo"] in ("reservado", "desreservado")]
    if reserva and reserva[-1]["tipo"] == "reservado":
        return r("reservado_desaparecido")

    fin = ctx.get("fin") or a.get("fin_en") or a.get("ultima_vez")
    inicio = ctx.get("inicio") or a.get("publicado_en") or a.get("primera_vez")
    movimientos = [e["en"] for e in eventos if e["tipo"] in ("precio", "reservado", "desreservado", "reaparecido")]
    ultimo_mov = max([inicio] + movimientos) if inicio else (max(movimientos) if movimientos else None)
    quieto = _dias(ultimo_mov, fin)
    if quieto is not None and quieto > p["dias_viejo"]:
        return r("viejo")

    bajadas = [e for e in eventos if e["tipo"] == "precio" and _bajo(e)]
    if bajadas or precio < float(a.get("precio_inicial") or precio) - 0.01:
        return r("bajada_desaparecido")

    dias = _dias(inicio, fin)
    normal = (not ref) or precio <= p["precio_normal_max"] * ref
    if dias is not None and dias < ctx.get("dias_rapido", p["dias_rapido_defecto"]) and normal:
        return r("rapido")
    return r("desaparecido")


# ───────────── señales de «¿fue venta?» (puras) ─────────────

def _ini(a: dict):
    return a.get("publicado_en") or a.get("primera_vez")


def preciso(a: dict) -> bool:
    """¿Sabemos con ±HORAS_PRECISO cuándo terminó? (el 404 llegó poco después de verlo vivo).
    Los vendidos siempre: su detalle es el de la venta."""
    if a.get("estado") == "vendido":
        return True
    fin, uv = a.get("fin_en"), a.get("ultima_vez")
    return bool(fin and uv and (fin - uv).total_seconds() <= HORAS_PRECISO * 3600)


def fin_estimado(a: dict):
    """Fin del anuncio: si el 404 llegó mucho después de verlo vivo (cola de detalle atrasada), el punto medio."""
    fin, uv = a.get("fin_en") or a.get("ultima_vez"), a.get("ultima_vez")
    if fin and uv and fin > uv and (fin - uv).total_seconds() > HORAS_PRECISO * 3600:
        return uv + (fin - uv) / 2
    return fin


def mismo_articulo(a: dict, o: dict) -> bool:
    """Mismo vendedor (lo comprueba quien llama) y mismo objeto: foto casi igual, o título casi idéntico con
    precio parecido (60-130 %)."""
    d = distancia_hash(a.get("foto_hash"), o.get("foto_hash"))
    if d is not None and d <= MAX_HAMMING:
        return True
    if parecido_titulo(a.get("titulo"), o.get("titulo")) >= DUP_MIN_TITULO:
        pa, po = float(a.get("precio") or 0), float(o.get("precio") or 0)
        return pa > 0 and 0.6 * pa <= po <= 1.3 * pa
    return False


def es_duplicado(a: dict, otros: list[dict]) -> bool:
    """¿El artículo de `a` (terminado sin marcarse vendido) siguió a la venta, o ya cuenta, en otro anuncio del
    mismo vendedor? `otros`: sus otros anuncios (no descartados). Ciertos si alguno, que convivió con `a`, está
    vivo, se vendió o terminó > DUP_HORAS después; si terminaron juntos (±DUP_HORAS) cuenta solo uno."""
    a_ini, a_fin = _ini(a), a.get("fin_en") or a.get("ultima_vez")
    if not a_fin:
        return False
    for o in otros:
        if o["id"] == a["id"] or o.get("estado") in ("descartado", "republicado") or not mismo_articulo(a, o):
            continue
        if o.get("id") == a.get("republicado_de") or o.get("republicado_de") == a["id"]:
            continue
        o_ini, o_fin = _ini(o), o.get("fin_en") or o.get("ultima_vez")
        vivo = o.get("estado") in ("activo", "reservado")
        if o_ini and o_ini > a_fin + VENTANA:
            continue
        if not vivo and o_fin and a_ini and o_fin <= a_ini:
            continue                                        # copia anterior, ya terminada
        if vivo or o.get("estado") == "vendido":
            return True
        if not o_fin:
            continue
        dif = (o_fin - a_fin).total_seconds()
        if dif > DUP_HORAS * 3600:
            return True                                     # la otra copia siguió a la venta
        if abs(dif) <= DUP_HORAS * 3600 and (o_fin, o["id"]) > (a_fin, a["id"]):
            return True                                     # terminaron juntas: cuenta la otra
    return False


def retirados_a_la_vez(a: dict, otros: list[dict]) -> int:
    """Nº de OTROS artículos del mismo vendedor que desaparecieron (sin venderse) a ±HORAS_BLOQUE de `a`, con
    los dos fines precisos: cuenta borrada, timo retirado o limpieza; casi nunca ventas."""
    if not preciso(a):
        return 0
    a_fin = a.get("fin_en") or a.get("ultima_vez")
    n = 0
    for o in otros:
        if o["id"] == a["id"] or o.get("estado") != "desaparecido" or not preciso(o) or mismo_articulo(a, o):
            continue
        if abs((o["fin_en"] - a_fin).total_seconds()) <= HORAS_BLOQUE * 3600:
            n += 1
    return n


def conversaciones_utiles(a: dict) -> int | None:
    """Chats del último vistazo, solo si es fiable (fin preciso)."""
    c = a.get("conversaciones")
    return int(c) if c is not None and preciso(a) else None


def _odds(p: float) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return p / (1 - p)


def peso_por_senales(peso: float, motivo: str, conv: int | None, bloque: int, apr: dict | None = None) -> float:
    """Peso final de una venta NO confirmada: el peso base del motivo (probabilidad a priori) actualizado por Bayes
    con las señales del anuncio. Confirmadas (vendido/propia) y pesos 0 no se tocan."""
    if peso <= 0 or motivo in SEGUROS:
        return peso
    apr = apr or {}
    lr = 1.0
    if conv is not None:
        lr *= apr.get("lr_sin", LR_SIN_CONVERSACIONES) if conv == 0 else apr.get("lr_con", LR_CON_CONVERSACIONES)
    if bloque:
        lr *= LR_BLOQUE.get(bloque, min(LR_BLOQUE.values()))
    o = _odds(peso) * lr
    return round(min(PESO_MAX_SUPUESTA, o / (1 + o)), 3)


def aprender_prob_venta(muestras: list[tuple[str, int | None]]) -> dict:
    """Qué parte de cada motivo son ventas de verdad, por los chats. `muestras`: (motivo, conversaciones o None);
    'vendido' = ventas seguras, 'republicado' = seguro que NO. Si los vendidos tienen 0 chats en proporción s, los
    no vendidos en nr y el motivo en z, la parte de ventas es (nr − z) / (nr − s). Función pura.
    Devuelve {"lr_sin", "lr_con", "prob": {motivo: π}, "n": {motivo: n}, "cero_chats": {motivo: z}}; sin datos
    suficientes, solo los valores por defecto."""
    cuenta: dict[str, list[int]] = {}
    for m, conv in muestras:
        if conv is None:
            continue
        x = cuenta.setdefault(m, [0, 0])
        x[0] += 1
        x[1] += conv == 0
    z = {m: x[1] / x[0] for m, x in cuenta.items() if x[0]}
    n = {m: x[0] for m, x in cuenta.items()}
    out = {"lr_sin": LR_SIN_CONVERSACIONES, "lr_con": LR_CON_CONVERSACIONES, "prob": {}, "n": n,
           "cero_chats": {m: round(v, 3) for m, v in z.items()}}
    if n.get("vendido", 0) < MIN_APRENDER or n.get("republicado", 0) < MIN_APRENDER:
        return out
    s, nr = z["vendido"], z["republicado"]
    if nr - s < 0.2:                       # la señal no separa: no se aprende nada
        return out
    out["lr_sin"] = round(min(0.5, max(LR_MIN_SIN, s / nr)), 3)
    out["lr_con"] = round(min(LR_MAX_CON, max(1.0, (1 - s) / (1 - nr))), 3)
    for m, zm in z.items():
        if m in ("vendido", "republicado") or n[m] < MIN_APRENDER:
            continue
        out["prob"][m] = round(min(0.95, max(0.05, (nr - zm) / (nr - s))), 3)
    return out


def pesos_base(pesos: dict, apr: dict, manual: dict | None = None) -> dict:
    """Peso base de cada motivo: el de config mezclado con la parte de ventas aprendida (n / (n + K_APRENDER)).
    Lo que Pau fija a mano (`ajustes.mercado_pesos`) manda."""
    out = dict(pesos)
    for m, pi in (apr.get("prob") or {}).items():
        if m in SEGUROS or m in (manual or {}) or out.get(m, 0) <= 0:
            continue
        k = apr["n"][m] / (apr["n"][m] + K_APRENDER)
        out[m] = round(k * pi + (1 - k) * out[m], 3)
    return out


def _bajo(e: dict) -> bool:
    try:
        antes = float((e.get("antes") or {}).get("precio"))
        despues = float((e.get("despues") or {}).get("precio"))
        return despues < antes
    except (TypeError, ValueError):
        return False


def _sincronizar_propias(c) -> int:
    """Ventas propias del stock → anuncio sintético 'propia:<id>'."""
    filas = c.execute("""
        select s.*, f.nicho as f_nicho, a.extras as a_extras
        from stock s left join fichas f on f.id = s.ficha_id left join anuncios a on a.id = s.anuncio_id
        where s.estado = 'vendido' and s.precio_venta is not null""").fetchall()
    for s in filas:
        aid = f"propia:{s['id']}"
        fin = s["vendido_en"] or datetime.now(timezone.utc)
        c.execute("""
            insert into anuncios (id, plataforma, item_id, nicho, titulo, precio, precio_inicial, ficha_id, grado,
                                  extras, estado, publicado_en, primera_vez, ultima_vez, fin_en,
                                  normalizado_en, normalizado_por, conf_norm)
            values (%s,'propia',%s,%s,%s,%s,%s,%s,%s,%s::jsonb,'vendido',%s,%s,%s,%s,now(),'propia',1)
            on conflict (id) do update set titulo=excluded.titulo, precio=excluded.precio,
                precio_inicial=excluded.precio_inicial, ficha_id=excluded.ficha_id, grado=excluded.grado,
                extras=excluded.extras, publicado_en=excluded.publicado_en, fin_en=excluded.fin_en,
                ultima_vez=excluded.ultima_vez""",
                  (aid, str(s["id"]), s["f_nicho"], s["titulo"], s["precio_venta"],
                   s["precio_publicado"] or s["precio_venta"], s["ficha_id"], s["grado"],
                   json.dumps(s["a_extras"] or {}), s["publicado_en"] or s["comprado_en"],
                   s["publicado_en"] or s["comprado_en"], fin, fin))
        dias = _dias(s["publicado_en"] or s["comprado_en"], fin)
        c.execute("""
            insert into ventas (anuncio_id, ficha_id, grado, precio, peso, motivo, dias, fecha, propia)
            values (%s,%s,%s,%s,1,'propia',%s,%s,true)
            on conflict (anuncio_id) do update set ficha_id=excluded.ficha_id, grado=excluded.grado,
                precio=excluded.precio, peso=1, motivo='propia', dias=excluded.dias, fecha=excluded.fecha, propia=true""",
                  (aid, s["ficha_id"], s["grado"], s["precio_venta"], dias, fin))
    # stock que ya no está vendido (devuelto, corregido…) → fuera
    c.execute("""delete from ventas v where v.propia and not exists (
                   select 1 from stock s where 'propia:' || s.id = v.anuncio_id
                   and s.estado = 'vendido' and s.precio_venta is not null)""")
    return len(filas)


def detectar_ventas() -> int:
    """Clasifica todos los anuncios terminados y escribe `ventas`. Devuelve nº de filas con peso > 0
    (incluidas las propias)."""
    p = config.parametros()
    pesos = config.pesos()
    manual = ajuste("mercado_pesos") or {}
    with conn() as c:
        n_propias = _sincronizar_propias(c)

        anuncios = c.execute(f"""
            select id, ficha_id, grado, precio, precio_inicial, estado, problemas, vendedor_id, titulo, foto_hash,
                   conversaciones, publicado_en, primera_vez, ultima_vez, fin_en, republicado_de
            from anuncios where estado in {TERMINADOS} and plataforma <> 'propia'""").fetchall()
        if not anuncios:
            n = c.execute("select count(*) n from ventas").fetchone()["n"]
            return n
        ids = [a["id"] for a in anuncios]

        historial: dict[str, list] = {}
        for e in c.execute("""select anuncio_id, en, tipo, antes, despues from historial
                              where anuncio_id = any(%s) order by anuncio_id, en, id""", (ids,)):
            historial.setdefault(e["anuncio_id"], []).append(e)

        # referencia de precio por ficha: mediana de todo lo visto (≥ 3 anuncios)
        ref = {r["ficha_id"]: float(r["m"]) for r in c.execute("""
            select ficha_id, percentile_cont(0.5) within group (order by precio) m, count(*) n
            from anuncios where ficha_id is not null and plataforma <> 'propia' and precio >= 1
            group by ficha_id having count(*) >= 3""")}

        republicados = {r["republicado_de"] for r in c.execute(
            "select distinct republicado_de from anuncios where republicado_de is not null")}

        # cadenas de republicación: el artículo lleva a la venta desde el primer anuncio de la cadena
        enlaces = {r["id"]: (r["republicado_de"], r["ini"]) for r in c.execute("""
            select id, republicado_de, coalesce(publicado_en, primera_vez) ini from anuncios
            where republicado_de is not null
               or id in (select republicado_de from anuncios where republicado_de is not null)""")}

        def inicio_cadena(aid):
            ini, vistos = None, set()
            while aid in enlaces and aid not in vistos:
                vistos.add(aid)
                de, i = enlaces[aid]
                ini = i if i and (ini is None or i < ini) else ini
                aid = de
            return ini

        # otros anuncios de los mismos vendedores (duplicados y retiradas en bloque)
        vendedores = list({a["vendedor_id"] for a in anuncios if a["vendedor_id"]})
        del_vendedor: dict[str, list] = {}
        for r in c.execute("""select id, vendedor_id, titulo, precio, foto_hash, estado, publicado_en, primera_vez,
                                     ultima_vez, fin_en, republicado_de
                              from anuncios where vendedor_id = any(%s) and plataforma <> 'propia'
                                and estado <> 'descartado'""", (vendedores,)):
            del_vendedor.setdefault(r["vendedor_id"], []).append(r)

        tiendas_ficha = {(r["vendedor_id"], r["ficha_id"]) for r in c.execute("""
            select vendedor_id, ficha_id from anuncios
            where vendedor_id is not null and ficha_id is not null and plataforma <> 'propia'
            group by 1, 2 having count(*) >= %s""", (p["tienda_misma_ficha"],))}
        por_titulo: dict[tuple, int] = {}
        for r in c.execute("""select vendedor_id, titulo from anuncios
                              where vendedor_id is not null and plataforma <> 'propia'"""):
            k = (r["vendedor_id"], _titulo_clave(r["titulo"]))
            por_titulo[k] = por_titulo.get(k, 0) + 1

        # mediana de días hasta venta por ficha (ventas seguras ya conocidas)
        dias_ficha: dict[int, float] = {}
        tmp: dict[int, list] = {}
        for r in c.execute("""select ficha_id, dias from ventas where ficha_id is not null and dias is not null
                              and motivo in ('vendido','reservado_desaparecido','propia')"""):
            tmp.setdefault(r["ficha_id"], []).append(float(r["dias"]))
        for f, ds in tmp.items():
            if len(ds) >= p["min_ventas_mediana_dias"]:
                dias_ficha[f] = statistics.median(ds)

        # cuentas «hermanas» (id casi consecutivo = altas en tanda) vistas a ±racimo_dias
        k = int(p.get("racimo_prefijo", 7))
        por_prefijo: dict[str, list] = {}
        for r in c.execute("""select vendedor_id, min(primera_vez) pv from anuncios
                              where vendedor_id is not null and length(vendedor_id) >= 10 and plataforma <> 'propia'
                              group by vendedor_id"""):
            if _ID_WALLAPOP.fullmatch(r["vendedor_id"]):
                por_prefijo.setdefault(r["vendedor_id"][:k], []).append((r["vendedor_id"], r["pv"]))

        def racimo(a) -> bool:
            v = a.get("vendedor_id")
            if not v or not _ID_WALLAPOP.fullmatch(v) or not a.get("primera_vez"):
                return False
            dias = float(p.get("racimo_dias", 7))
            n = sum(1 for w, pv in por_prefijo.get(v[:k], [])
                    if w != v and pv and abs((pv - a["primera_vez"]).total_seconds()) <= dias * 86400)
            return n >= int(p.get("racimo_min", 2))

        # 1.ª pasada: motivo de cada anuncio + muestras para aprender qué parte de cada motivo son ventas
        clasificados, muestras = [], []
        for a in anuncios:
            ev = historial.get(a["id"], [])
            otros = del_vendedor.get(a["vendedor_id"], []) if a["vendedor_id"] else []
            ctx = {
                "ref": ref.get(a["ficha_id"]),
                "dias_rapido": dias_ficha.get(a["ficha_id"], p["dias_rapido_defecto"]),
                "republicado": a["id"] in republicados,
                "racimo": racimo(a),
                "tienda": (a["vendedor_id"], a["ficha_id"]) in tiendas_ficha
                          or por_titulo.get((a["vendedor_id"], _titulo_clave(a["titulo"])), 0) >= p["tienda_mismo_titulo"],
                "duplicado": a["estado"] == "desaparecido" and es_duplicado(a, otros),
                "inicio": inicio_cadena(a["id"]),
                "fin": fin_estimado(a),
            }
            motivo, _ = clasificar(a, ev, ctx, p, pesos)
            clasificados.append((a, ctx, motivo, otros))
            muestras.append((motivo, conversaciones_utiles(a)))

        apr = aprender_prob_venta(muestras)
        base = pesos_base(pesos, apr, manual)

        filas, ceros = [], []
        for a, ctx, motivo, otros in clasificados:
            peso = base.get(motivo, 0.0)
            if peso > 0 and motivo not in SEGUROS:
                peso = peso_por_senales(peso, motivo, conversaciones_utiles(a), retirados_a_la_vez(a, otros), apr)
            if peso < PESO_MIN:
                ceros.append(a["id"])
                continue
            filas.append((a["id"], a["ficha_id"], a["grado"], a["precio"], peso, motivo,
                          _dias(ctx["inicio"] or a["publicado_en"] or a["primera_vez"], ctx["fin"]), ctx["fin"]))

        propias = [(r["ficha_id"], r["grado"], r["precio"]) for r in c.execute(
            "select ficha_id, grado, precio from ventas where propia and ficha_id is not null")]
        filas, sospechosas = filtrar_por_confirmadas(filas, p, propias)
        ceros += sospechosas
        if filas:
            c.cursor().executemany("""
                insert into ventas (anuncio_id, ficha_id, grado, precio, peso, motivo, dias, fecha, propia)
                values (%s,%s,%s,%s,%s,%s,%s,%s,false)
                on conflict (anuncio_id) do update set ficha_id=excluded.ficha_id, grado=excluded.grado,
                    precio=excluded.precio, peso=excluded.peso, motivo=excluded.motivo, dias=excluded.dias,
                    fecha=excluded.fecha
                where not ventas.propia""", filas)
        if ceros:
            c.execute("delete from ventas where anuncio_id = any(%s) and not propia", (ceros,))
        # anuncios que volvieron a estar activos (reaparecidos) o republicados ya no son venta
        c.execute("""delete from ventas v using anuncios a where a.id = v.anuncio_id and not v.propia
                     and a.estado in ('activo','reservado','republicado')""")

    # transparencia: qué parte de cada motivo se cree venta y con qué señales (lo enseña el asistente/la web)
    try:
        poner_ajuste("mercado_prob_venta", {**apr, "pesos_base": {m: base[m] for m in base if base[m] > 0},
                                            "en": datetime.now(timezone.utc).isoformat()})
    except Exception:  # noqa: BLE001 — informativo; no para mercado
        pass
    if n_propias >= p["min_propias_recalibrar"]:
        recalibrar_pesos(base)
    # Correcciones de Pau (13/11): ventas falsas / precio corregido / vendedores con ventas falsas. Después de
    # todo lo anterior, que reescribe pesos y motivos.
    from ..correcciones import ajustar_ventas
    ajustar_ventas()
    with conn() as c:
        return c.execute("select count(*) n from ventas").fetchone()["n"]


CONFIRMADAS = ("vendido", "reservado_desaparecido", "propia")


def filtrar_por_confirmadas(filas: list[tuple], p: dict, propias: list[tuple] = ()) -> tuple[list[tuple], list[str]]:
    """Quita las ventas SUPUESTAS (desaparecido, rápido…) muy por debajo de las CONFIRMADAS de la misma ficha
    (vendido / reservado y desaparecido / propias), comparando en precio de grado B. 13/11: el iPhone 17 Pro Max
    tenía 16 «ventas rápidas» a 605-845 € (timos que Wallapop retira en horas) y 4 vendidos de verdad a 950-1.100 €;
    con ellas el precio de mercado salía 665 € y los timos a 611 € parecían normales.
    `filas`: (anuncio_id, ficha_id, grado, precio, peso, motivo, dias, fecha) · `propias`: (ficha_id, grado, precio).
    Las supuestas por encima de SUPUESTA_MAX_FRAC × esa mediana pesan FACTOR_CARA (13/11: el 62 % no tenía ningún
    chat; casi todo retiradas de anuncios caros).
    Función pura. Devuelve (filas buenas, ids fuera)."""
    frac = float(p.get("supuesta_min_frac_confirmadas", 0.75))
    min_n = int(p.get("min_confirmadas_filtro", 3))
    fac = config.FACTOR_GRADO_DEFECTO

    def en_b(precio, grado):
        return float(precio) / fac.get(grado or "B", 1.0)

    conf: dict = {}
    for f in filas:
        if f[5] in CONFIRMADAS and f[1] is not None:
            conf.setdefault(f[1], []).append(en_b(f[3], f[2]))
    for fid, grado, precio in propias:
        conf.setdefault(fid, []).append(en_b(precio, grado))
    ref = {fid: statistics.median(v) for fid, v in conf.items() if len(v) >= min_n}
    buenas, fuera = [], []
    for f in filas:
        r = ref.get(f[1])
        if r and f[5] not in CONFIRMADAS and en_b(f[3], f[2]) < frac * r:
            fuera.append(f[0])
        elif r and f[5] not in CONFIRMADAS and en_b(f[3], f[2]) > SUPUESTA_MAX_FRAC * r:
            peso = round(float(f[4]) * FACTOR_CARA, 3)
            if peso < PESO_MIN:
                fuera.append(f[0])
            else:
                buenas.append((*f[:4], peso, *f[5:]))
        else:
            buenas.append(f)
    return buenas, fuera


def recalibrar_pesos(antes: dict | None = None) -> dict:
    """Compara el precio de cada tipo de venta detectada con nuestras ventas reales (propias) de la
    misma ficha y grado (±45 días). Un motivo cuyos precios se alejan más de lo real que los 'vendido'
    pierde peso; uno que acierta lo gana (sin pasar de 1). Mezcla con el defecto según nº de casos.
    Escribe `ajustes.mercado_pesos_aprendidos` y reescala los pesos en `ventas` (nuevo / `antes`, el peso base con
    que se escribieron), sin perder el ajuste por señales de cada anuncio."""
    antes = dict(antes or config.pesos())
    with conn() as c:
        pares = c.execute("""
            select v.motivo, v.precio, (select percentile_cont(0.5) within group (order by p.precio)
                                         from ventas p where p.propia and p.ficha_id = v.ficha_id
                                         and coalesce(p.grado,'B') = coalesce(v.grado,'B')
                                         and abs(extract(epoch from p.fecha - v.fecha)) < 45*86400) ref
            from ventas v where not v.propia and v.ficha_id is not null""").fetchall()
    errores: dict[str, list[float]] = {}
    for r in pares:
        if r["ref"]:
            errores.setdefault(r["motivo"], []).append(abs(float(r["precio"]) / float(r["ref"]) - 1))
    if not errores:
        return {}
    e = {m: statistics.median(v) for m, v in errores.items()}
    n = {m: len(v) for m, v in errores.items()}
    e_ref = e["vendido"] if n.get("vendido", 0) >= 5 else 0.08
    nuevos = {}
    for m, def_ in config.PESOS_DEFECTO.items():
        if def_ <= 0 or m not in e:
            continue
        objetivo = min(1.0, def_ * max(0.4, min(1.3, (e_ref + 0.05) / (e[m] + 0.05))))
        k = n[m] / (n[m] + 20)
        nuevos[m] = round(k * objetivo + (1 - k) * def_, 3)
    nuevos["vendido"] = 1.0
    datos = {"pesos": nuevos, "error_mediano": {m: round(v, 4) for m, v in e.items()}, "n": n,
             "en": datetime.now(timezone.utc).isoformat()}
    poner_ajuste("mercado_pesos_aprendidos", datos)
    pesos = config.pesos()     # respeta el manual si lo hay
    with conn() as c:
        for m, w in pesos.items():
            if m in SEGUROS or w <= 0 or antes.get(m, 0) <= 0 or abs(w - antes[m]) < 1e-6:
                continue
            c.execute("""update ventas set peso = round(least(%s, peso * %s)::numeric, 3)
                         where motivo=%s and not propia""", (PESO_MAX_SUPUESTA, w / antes[m], m))
    return datos
