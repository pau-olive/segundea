"""Cola de trabajos de los botones «Actualizar ahora», «Actualizar mercado» y «Tasar».

La API (y Telegram/el asistente) llaman a `crear_tarea(tipo, params)`, que aplica el límite por hora
(`ajustes.limite_botones_hora`) y el enfriamiento (lo mismo pedido hace < 5 min ⇒ la misma tarea).
El proceso `python -m segundea tareas` (→ `main(args)`) las va cogiendo con
`SELECT … FOR UPDATE SKIP LOCKED`, escribe `progreso` con textos claros y deja `resultado` o `error`.

Tipos y parámetros:
  actualizar_ficha  {"ficha_id": 12}                    ~30-60 s
  actualizar_nicho  {"nicho": "consolas"}               5-15 min
  tasar             {"texto": "ps5 digital con 2 mandos", "foto_base64": opcional, "nicho": opcional}
  recalcular        {}                                  mercado + oportunidades de todo

Cada tarea tiene un tiempo máximo: se comprueba entre pasos y, además, el proceso principal ejecuta
cada tarea en un proceso hijo que mata si se pasa (por si una petición se queda colgada).

Los módulos radar/normalizar/mercado/oportunidades los escriben otros agentes: se importan dentro
de las funciones y se usan solo con las firmas de CONTRATO.md.
"""
import argparse
import base64
import binascii
import hashlib
import importlib
import json
import multiprocessing
import re
import threading
import time

from . import config
from .db import conn
from .salud import fallo, latido

TIPOS = ("actualizar_ficha", "actualizar_nicho", "tasar", "recalcular")
RAPIDAS = ["actualizar_ficha", "tasar"]          # las que no deben esperar detrás de una de 15 min
MAX_SEG = {"actualizar_ficha": 240, "actualizar_nicho": 1800, "tasar": 300, "recalcular": 1800}
ENFRIAMIENTO_SEG = 300
MARGEN_HIJO_SEG = 20          # el padre mata al hijo si pasa de max_seg + esto
ESPERA_VACIA_SEG = 1.5
ESPERA_ERROR_SEG = 10
FOTO_MAX_BYTES = 5 * 1024 * 1024
MUESTRA_NICHO = 200           # activos que se revisan en «Actualizar mercado»
MAX_ACTIVOS_FICHA = 80


class LimiteSuperado(Exception):
    """Se ha pasado de `limite_botones_hora`. `reintentar_en_seg`: cuándo vuelve a haber hueco."""

    def __init__(self, reintentar_en_seg: int, mensaje: str | None = None):
        self.reintentar_en_seg = int(reintentar_en_seg)
        super().__init__(mensaje or f"Has llegado al límite de actualizaciones por hora. "
                                    f"Prueba otra vez en {_minutos(self.reintentar_en_seg)}.")


class ErrorTarea(Exception):
    """Error esperado, con un texto que se le puede enseñar a Pau tal cual."""


class TiempoAgotado(ErrorTarea):
    pass


def _minutos(seg: int) -> str:
    return f"{seg} s" if seg < 90 else f"{round(seg / 60)} min"


def _mod(nombre: str):
    """Módulo hermano (radar, normalizar…) importado en el momento: puede que aún no exista."""
    return importlib.import_module(f"segundea.{nombre}")


def _j(x) -> str:
    return json.dumps(x, default=str, ensure_ascii=False)


# ───────────────────────── Crear tareas ─────────────────────────

def _texto_norm(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "").strip().lower())


def _foto_limpia(foto: str | None) -> str | None:
    """Quita el prefijo «data:image/...;base64,» y espacios. None si no hay foto."""
    if not foto:
        return None
    foto = foto.strip()
    if foto.startswith("data:"):
        foto = foto.split(",", 1)[-1]
    return re.sub(r"\s+", "", foto) or None


def _preparar(c, tipo: str, params: dict) -> dict:
    """Valida y normaliza los parámetros; añade `clave` (lo que se compara en el enfriamiento)."""
    params = dict(params or {})
    if tipo == "actualizar_ficha":
        fid = params.get("ficha_id", params.get("id"))
        try:
            fid = int(fid)
        except (TypeError, ValueError):
            raise ValueError("Falta el número de ficha a actualizar") from None
        if not c.execute("select 1 from fichas where id=%s", (fid,)).fetchone():
            raise ValueError(f"No existe la ficha {fid}")
        return {"ficha_id": fid, "clave": f"ficha:{fid}"}
    if tipo == "actualizar_nicho":
        nicho = str(params.get("nicho", params.get("id")) or "").strip().lower()
        if not nicho:
            raise ValueError("Falta el nicho a actualizar")
        hay = c.execute("select 1 from busquedas where nicho=%s and activa limit 1", (nicho,)).fetchone()
        if not hay:
            raise ValueError(f"No hay búsquedas activas del nicho «{nicho}»")
        return {"nicho": nicho, "clave": f"nicho:{nicho}"}
    if tipo == "tasar":
        texto = (params.get("texto") or "").strip()
        foto = _foto_limpia(params.get("foto_base64"))
        if not texto and not foto:
            raise ValueError("Escribe qué quieres tasar (o manda una foto)")
        foto_sha = hashlib.sha1(foto.encode()).hexdigest()[:16] if foto else ""
        out = {"texto": texto, "clave": f"tasar:{_texto_norm(texto)}|{foto_sha}"}
        if foto:
            out["foto_base64"] = foto
        if params.get("nicho"):
            out["nicho"] = str(params["nicho"]).strip().lower()
        return out
    if tipo == "recalcular":
        return {"clave": "recalcular"}
    raise ValueError(f"Tipo de tarea desconocido: {tipo}")


def crear_tarea(tipo: str, params: dict) -> int:
    """Encola una tarea y devuelve su id.
    - Si lo mismo (misma ficha / nicho / texto de tasar) se pidió hace < 5 min, o aún está pendiente
      o en curso, devuelve esa tarea y no gasta cupo.
    - Si ya hay `limite_botones_hora` tareas en la última hora, lanza LimiteSuperado.
    - ValueError si los parámetros no valen (texto en español para enseñarlo)."""
    if tipo not in TIPOS:
        raise ValueError(f"Tipo de tarea desconocido: {tipo}")
    with conn() as c:
        # Un solo creador a la vez: así dos clics simultáneos no se saltan el límite ni duplican.
        c.execute("select pg_advisory_xact_lock(hashtext('segundea.tareas.crear'))")
        p = _preparar(c, tipo, params)
        previa = c.execute(
            """select id from tareas
               where tipo=%s and params->>'clave'=%s
                 and (estado in ('pendiente','en_curso')
                      or (estado='hecha' and creada_en > now() - make_interval(secs => %s)))
               order by id desc limit 1""",
            (tipo, p["clave"], ENFRIAMIENTO_SEG)).fetchone()
        if previa:
            return previa["id"]
        lim = c.execute("select valor from ajustes where clave='limite_botones_hora'").fetchone()
        limite = int(lim["valor"]) if lim else 20
        filas = c.execute(
            """select extract(epoch from now() - creada_en) as edad from tareas
               where creada_en > now() - interval '1 hour' order by creada_en""").fetchall()
        if len(filas) >= limite:
            # vuelve a haber hueco cuando salga de la ventana la tarea que deja el cupo justo por debajo
            edad = float(filas[len(filas) - limite]["edad"]) if limite > 0 else 0.0
            raise LimiteSuperado(max(1, int(3600 - edad) + 1))
        r = c.execute("""insert into tareas (tipo, params, progreso) values (%s, %s::jsonb, 'En cola…')
                         returning id""", (tipo, _j(p))).fetchone()
        return r["id"]


def uso_botones() -> dict:
    """Para GET /api/limites: {"usados_hora": n, "limite_hora": n}."""
    with conn() as c:
        n = c.execute("select count(*) as n from tareas where creada_en > now() - interval '1 hour'").fetchone()["n"]
        lim = c.execute("select valor from ajustes where clave='limite_botones_hora'").fetchone()
    return {"usados_hora": n, "limite_hora": int(lim["valor"]) if lim else 20}


# ───────────────────────── Coger y ejecutar ─────────────────────────

def coger_tarea(tipos: list[str] | None = None) -> dict | None:
    """Marca como en curso la pendiente más antigua (de esos tipos) y la devuelve. Seguro con varios
    procesos a la vez: FOR UPDATE SKIP LOCKED hace que cada tarea la coja uno solo."""
    with conn() as c:
        return c.execute(
            """update tareas t set estado='en_curso', empezada_en=now(), progreso='Empezando…'
               where t.id = (select id from tareas
                             where estado='pendiente' and (%(tipos)s::text[] is null or tipo = any(%(tipos)s::text[]))
                             order by creada_en, id
                             for update skip locked limit 1)
               returning t.*""", {"tipos": tipos}).fetchone()


class Contexto:
    """Lo que recibe cada tipo de tarea: escribir progreso y vigilar el tiempo máximo."""

    def __init__(self, tarea_id: int, max_seg: float):
        self.tarea_id = tarea_id
        self.max_seg = max_seg
        self.fin = time.monotonic() + max_seg
        self.progreso = "Empezando…"

    def comprobar(self) -> None:
        if time.monotonic() > self.fin:
            raise TiempoAgotado(f"Ha tardado más de {_minutos(int(self.max_seg))} y se ha cortado "
                                f"(iba por: {self.progreso.rstrip('…')}).")

    def paso(self, texto: str) -> None:
        self.comprobar()
        self.progreso = texto
        with conn() as c:
            c.execute("update tareas set progreso=%s where id=%s and estado='en_curso'", (texto, self.tarea_id))


def _cerrar(tarea_id: int, estado: str, progreso: str, resultado=None, error: str | None = None) -> None:
    with conn() as c:
        c.execute("""update tareas set estado=%s, progreso=%s, resultado=%s::jsonb, error=%s,
                            terminada_en=now(), params = params - 'foto_base64'
                     where id=%s and estado='en_curso'""",
                  (estado, progreso, _j(resultado) if resultado is not None else None, error, tarea_id))


def ejecutar(tarea: dict, max_seg: float | None = None) -> None:
    """Ejecuta una tarea ya marcada 'en_curso' y la deja 'hecha' o 'error'. Nunca lanza."""
    max_seg = max_seg or MAX_SEG.get(tarea["tipo"], 300)
    ctx = Contexto(tarea["id"], max_seg)
    inicio = time.monotonic()
    try:
        resultado = HANDLERS[tarea["tipo"]](ctx, tarea["params"] or {})
        resultado["duracion_seg"] = round(time.monotonic() - inicio, 1)
        _cerrar(tarea["id"], "hecha", "Hecho", resultado)
    except ErrorTarea as e:
        _cerrar(tarea["id"], "error", ctx.progreso, error=str(e))
    except Exception as e:  # noqa: BLE001 — una tarea rota no puede tumbar la cola
        from .limitador import Pausado
        if isinstance(e, Pausado):
            texto = f"Wallapop nos ha pedido ir más despacio y está en pausa ({e}). Prueba más tarde."
        else:
            texto = f"Error inesperado ({type(e).__name__}): {e}"
            try:
                fallo("tareas", e)
            except Exception:  # noqa: BLE001
                pass
        try:
            _cerrar(tarea["id"], "error", ctx.progreso, error=texto[:2000])
        except Exception as e2:  # noqa: BLE001 — sin BD: la recogerá recuperar_colgadas()
            print("tareas: no he podido cerrar la tarea", tarea["id"], e2, flush=True)


def _hijo(tarea_id: int, max_seg: float) -> None:
    """Punto de entrada del proceso hijo (spawn: intérprete limpio, su propio pool de conexiones)."""
    with conn() as c:
        tarea = c.execute("select * from tareas where id=%s", (tarea_id,)).fetchone()
    if tarea and tarea["estado"] == "en_curso":
        ejecutar(tarea, max_seg)


def ejecutar_aislado(tarea: dict, max_seg: float | None = None, objetivo=_hijo) -> None:
    """Como ejecutar(), pero en un proceso hijo que se mata si pasa del tiempo máximo."""
    max_seg = max_seg or MAX_SEG.get(tarea["tipo"], 300)
    p = multiprocessing.get_context("spawn").Process(target=objetivo, args=(tarea["id"], max_seg),
                                                    name=f"tarea-{tarea['id']}", daemon=True)
    p.start()
    p.join(max_seg + MARGEN_HIJO_SEG)
    if p.is_alive():
        p.terminate()
        p.join(5)
        if p.is_alive():
            p.kill()
            p.join(5)
        with conn() as c:
            prog = c.execute("select progreso from tareas where id=%s", (tarea["id"],)).fetchone()
        iba = (prog or {}).get("progreso") or ""
        _cerrar(tarea["id"], "error", iba,
                error=f"Ha tardado más de {_minutos(int(max_seg))} y se ha cortado"
                      + (f" (iba por: {iba.rstrip('…')})." if iba else "."))
    elif p.exitcode != 0:
        _cerrar(tarea["id"], "error", "", error=f"El proceso de la tarea se cayó (código {p.exitcode}).")
    else:
        # terminó bien pero, por si el hijo no llegó a cerrarla (p.ej. sin BD), no dejarla colgada
        _cerrar(tarea["id"], "error", "", error="La tarea terminó sin dejar resultado.")


def recuperar_colgadas() -> int:
    """Tareas 'en_curso' que llevan más que su máximo (+ margen): el proceso murió. Se marcan error."""
    caso = " ".join(f"when '{t}' then {s}" for t, s in MAX_SEG.items())
    with conn() as c:
        r = c.execute(f"""update tareas set estado='error', terminada_en=now(),
                                 error='Se interrumpió (se reinició el proceso de tareas). Vuelve a pedirla.',
                                 params = params - 'foto_base64'
                          where estado='en_curso'
                            and empezada_en < now() - make_interval(secs => (case tipo {caso} else 300 end) + 120)
                          returning id""").fetchall()
    return len(r)


# ───────────────────────── Tipos de tarea ─────────────────────────

def _ficha(fid: int) -> dict:
    with conn() as c:
        f = c.execute("select id, nombre, nicho, clave from fichas where id=%s", (fid,)).fetchone()
    if not f:
        raise ErrorTarea(f"La ficha {fid} ya no existe")
    return f


def _puntuar(ctx: Contexto, ids: list[str]) -> dict:
    """oportunidades.puntuar() de los anuncios activos y normalizados de esa lista."""
    oportunidades = _mod("oportunidades")
    if not ids:
        return {"puntuados": 0, "candidatas": 0}
    with conn() as c:
        vivos = [r["id"] for r in c.execute(
            "select id from anuncios where id = any(%s) and estado='activo' and ficha_id is not null",
            (list(set(ids)),)).fetchall()]
    ctx.paso(f"Calculando oportunidades ({len(vivos)} anuncios)…")
    candidatas, errores, primer_error = 0, 0, None
    for aid in vivos:
        ctx.comprobar()
        try:
            if oportunidades.puntuar(aid) is not None:
                candidatas += 1
        except Exception as e:  # noqa: BLE001 — un anuncio raro no tumba la actualización
            errores += 1
            primer_error = primer_error or f"{aid}: {type(e).__name__}: {e}"
    out = {"puntuados": len(vivos), "candidatas": candidatas}
    if errores:
        out.update(errores_puntuar=errores, primer_error=primer_error[:300])
    return out


def _actualizar_ficha(ctx: Contexto, p: dict) -> dict:
    radar, normalizar, mercado = _mod("radar"), _mod("normalizar"), _mod("mercado")
    f = _ficha(int(p["ficha_id"]))
    ctx.paso(f"Buscando «{f['nombre']}» en Wallapop…")
    ids = list(radar.buscar(f["nombre"], f["nicho"], paginas=2) or [])
    with conn() as c:
        activos = [r["id"] for r in c.execute(
            """select id from anuncios where ficha_id=%s and estado in ('activo','reservado')
               order by ultima_revision nulls first limit %s""", (f["id"], MAX_ACTIVOS_FICHA)).fetchall()]
    rev = {"revisados": 0, "cambios": 0}
    if activos:
        ctx.paso(f"Revisando {len(activos)} anuncios en venta (precio, reservados, vendidos)…")
        rev = radar.revisar(activos) or rev
    ctx.paso("Clasificando los anuncios nuevos…")
    normalizados = normalizar.normalizar_pendientes()
    ctx.paso("Detectando ventas…")
    ventas = mercado.detectar_ventas()
    ctx.paso("Recalculando precio…")
    precios = mercado.recalcular(f["id"])
    punt = _puntuar(ctx, ids + activos)
    return {"ficha_id": f["id"], "nombre": f["nombre"], "encontrados": len(ids),
            "revisados": rev.get("revisados", 0), "cambios": rev.get("cambios", 0),
            "normalizados": normalizados, "ventas_nuevas": ventas, "precios": precios, **punt}


def _actualizar_nicho(ctx: Contexto, p: dict) -> dict:
    radar, normalizar, mercado = _mod("radar"), _mod("normalizar"), _mod("mercado")
    oportunidades = _mod("oportunidades")
    nicho = p["nicho"]
    with conn() as c:
        busq = c.execute("select id, keywords from busquedas where nicho=%s and activa order by id",
                         (nicho,)).fetchall()
    encontrados, fallos = 0, []
    for i, b in enumerate(busq, 1):
        kw = b["keywords"] or nicho
        ctx.paso(f"Buscando «{kw}» en Wallapop ({i}/{len(busq)})…")
        try:
            encontrados += len(radar.buscar(b["keywords"] or "", nicho, paginas=2, busqueda_id=b["id"]) or [])
        except (ErrorTarea, TimeoutError):
            raise
        except Exception as e:  # noqa: BLE001
            from .limitador import Pausado
            if isinstance(e, Pausado):
                raise
            fallos.append(f"{kw}: {type(e).__name__}: {e}"[:200])
    if busq and len(fallos) == len(busq):
        raise ErrorTarea("No ha funcionado ninguna búsqueda en Wallapop: " + fallos[0])
    with conn() as c:
        muestra = [r["id"] for r in c.execute(
            """select id from anuncios where nicho=%s and estado in ('activo','reservado')
               order by ultima_revision nulls first, primera_vez limit %s""", (nicho, MUESTRA_NICHO)).fetchall()]
    rev = {"revisados": 0, "cambios": 0}
    if muestra:
        ctx.paso(f"Revisando una muestra de {len(muestra)} anuncios en venta…")
        rev = radar.revisar(muestra) or rev
    normalizados = 0
    while True:
        ctx.paso(f"Clasificando los anuncios nuevos… ({normalizados} hechos)")
        n = normalizar.normalizar_pendientes(500)
        normalizados += n
        if n < 500:
            break
    ctx.paso("Detectando ventas…")
    ventas = mercado.detectar_ventas()
    with conn() as c:
        fichas = [r["id"] for r in c.execute("select id from fichas where nicho=%s order by id", (nicho,)).fetchall()]
    precios = 0
    for i, fid in enumerate(fichas, 1):
        if i == 1 or i % 10 == 0:
            ctx.paso(f"Recalculando precios ({i}/{len(fichas)} productos)…")
        else:
            ctx.comprobar()
        precios += mercado.recalcular(fid) or 0
    ctx.paso("Calculando oportunidades…")
    punt = oportunidades.puntuar_pendientes()
    out = {"nicho": nicho, "busquedas": len(busq), "encontrados": encontrados,
           "revisados": rev.get("revisados", 0), "cambios": rev.get("cambios", 0),
           "normalizados": normalizados, "ventas_nuevas": ventas, "fichas": len(fichas),
           "precios": precios, "oportunidades": punt}
    if fallos:
        out["busquedas_fallidas"] = fallos
    return out


def _recalcular(ctx: Contexto, _p: dict) -> dict:
    mercado, oportunidades = _mod("mercado"), _mod("oportunidades")
    ctx.paso("Detectando ventas…")
    ventas = mercado.detectar_ventas()
    ctx.paso("Recalculando precios de todos los productos…")
    precios = mercado.recalcular(None)
    ctx.paso("Calculando oportunidades…")
    punt = oportunidades.puntuar_pendientes()
    return {"ventas_nuevas": ventas, "precios": precios, "oportunidades": punt}


# ── Tasar ──

def _ia_disponible() -> bool:
    with conn() as c:
        r = c.execute("select valor from ajustes where clave='ia_activa'").fetchone()
    return bool(r and r["valor"] is True and config.ANTHROPIC_API_KEY)


def _tipo_imagen(datos: bytes) -> str | None:
    if datos[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if datos[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "image/webp"
    if datos[:4] == b"GIF8":
        return "image/gif"
    return None


ESQUEMA_FOTO = {
    "type": "object",
    "properties": {
        "descripcion": {"type": "string"},
        "grado": {"type": "string", "enum": ["A", "B", "C", "D", "desconocido"]},
        "problemas_visibles": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["descripcion", "grado", "problemas_visibles"],
    "additionalProperties": False,
}

PROMPT_FOTO = """Eres el tasador de un revendedor de segunda mano (consolas, móviles, Lego).
Mira la foto y escribe en "descripcion" una línea en español como la escribiría un vendedor de Wallapop:
marca, modelo exacto y variante (capacidad, edición digital/estándar, número de set de Lego…),
accesorios que se ven (mandos, caja, cargador, juegos) y el estado visible.
No inventes lo que no se ve. Si no reconoces el modelo exacto, pon lo que sí se reconozca.
"grado": A como nuevo · B buen estado con uso leve · C uso visible (marcas, arañazos) · D muy gastado o dañado ·
"desconocido" si la foto no deja verlo.
"problemas_visibles": daños que se ven (pantalla rota, golpes, piezas que faltan…), lista vacía si ninguno."""


def _leer_foto(foto_b64: str, texto: str) -> dict:
    """Pide a Claude (visión) una descripción del producto de la foto. Lanza ErrorTarea si no puede."""
    import anthropic

    try:
        datos = base64.b64decode(foto_b64, validate=True)
    except (binascii.Error, ValueError):
        raise ErrorTarea("La foto no se ha podido leer (base64 incorrecto)") from None
    tipo = _tipo_imagen(datos)
    if not tipo:
        raise ErrorTarea("La foto no es JPG, PNG, WEBP ni GIF")
    if len(datos) > FOTO_MAX_BYTES:
        raise ErrorTarea("La foto pesa más de 5 MB; mándala más pequeña")
    pista = f"\nEl usuario ha escrito además: «{texto}»." if texto else ""
    cliente = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, timeout=90.0, max_retries=2)
    try:
        r = cliente.messages.create(
            model=config.MODELO_LECTOR,
            max_tokens=4000,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": ESQUEMA_FOTO}},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": tipo, "data": foto_b64}},
                {"type": "text", "text": PROMPT_FOTO + pista},
            ]}],
        )
    except anthropic.RateLimitError:
        raise ErrorTarea("La IA está saturada ahora mismo (límite de peticiones)") from None
    except anthropic.APIStatusError as e:
        raise ErrorTarea(f"La IA ha devuelto un error ({e.status_code})") from None
    except anthropic.APIConnectionError:
        raise ErrorTarea("No se ha podido conectar con la IA") from None
    if r.stop_reason == "refusal":
        raise ErrorTarea("La IA no ha querido analizar la foto")
    if r.stop_reason == "max_tokens":
        raise ErrorTarea("La respuesta de la IA se ha quedado a medias")
    txt = next((b.text for b in r.content if b.type == "text"), "")
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        raise ErrorTarea("La IA ha devuelto algo que no se entiende") from None


def _estimar_seguro(mercado, ficha_id, grado, extras) -> dict | None:
    """Para decidir si hace falta buscar más: si estimar falla o no hay datos, cuenta como «pocos datos»."""
    try:
        return mercado.estimar(ficha_id, grado, extras)
    except Exception:  # noqa: BLE001
        return None


def _pocos_datos(est: dict | None) -> bool:
    return not est or (est.get("n_comparables") or 0) < 5 or est.get("confianza") == "baja"


def _ajustes(*claves) -> dict:
    with conn() as c:
        filas = c.execute("select clave, valor from ajustes where clave = any(%s)", (list(claves),)).fetchall()
    return {r["clave"]: r["valor"] for r in filas}


def _cumple(sim: dict, aj: dict) -> bool:
    via = sim.get("elegida") or "A"
    d = sim.get(via) or {}
    minimo = aj.get("beneficio_min_arreglo", 50) if via == "B" else aj.get("beneficio_min", 30)
    return (d.get("beneficio") or 0) >= float(minimo) and (d.get("rentabilidad") or 0) >= float(aj.get("rentabilidad_min", 0.2))


def _precio_maximo(oportunidades, ficha_id, grado, extras, nicho, precio_venta) -> float | None:
    """Precio de compra más alto (en €) que aún llega al beneficio y la rentabilidad mínimos.
    Búsqueda binaria sobre simular(): el beneficio baja al subir el precio de compra."""
    aj = _ajustes("beneficio_min", "beneficio_min_arreglo", "rentabilidad_min")

    def ok(precio):
        return _cumple(oportunidades.simular(float(precio), ficha_id, grado, extras, None, nicho), aj)

    bajo, alto = 1, int(precio_venta or 0)
    if alto < 1 or not ok(bajo):
        return None
    if ok(alto):
        return float(alto)
    while alto - bajo > 1:
        medio = (bajo + alto) // 2
        if ok(medio):
            bajo = medio
        else:
            alto = medio
    return float(bajo)


def _seguir_busqueda(nicho: str | None, keywords: str) -> int | None:
    """Añade (o reactiva) una búsqueda del radar para seguir ese producto desde ahora."""
    keywords = _texto_norm(keywords)
    if not nicho or not keywords:
        return None
    with conn() as c:
        c.execute("select pg_advisory_xact_lock(hashtext('segundea.tareas.busquedas'))")
        r = c.execute("""select id from busquedas where plataforma='wallapop' and nicho=%s
                           and lower(keywords)=%s and categoria_id is null""", (nicho, keywords)).fetchone()
        if r:
            c.execute("update busquedas set activa=true where id=%s", (r["id"],))
            return r["id"]
        return c.execute("insert into busquedas (nicho, keywords, cada_seg) values (%s,%s,600) returning id",
                         (nicho, keywords)).fetchone()["id"]


def _tasar(ctx: Contexto, p: dict) -> dict:
    normalizar, mercado = _mod("normalizar"), _mod("mercado")
    texto = (p.get("texto") or "").strip()
    nicho = p.get("nicho")
    foto = p.get("foto_base64")
    avisos: list[str] = []

    ctx.paso("Identificando el producto…")
    ident = normalizar.identificar(texto, nicho) if texto else {
        "ficha_id": None, "clave": None, "nombre": None, "nicho": nicho, "grado": None,
        "extras": {}, "problemas": [], "conf": 0.0}
    texto_busqueda = texto
    vista = None
    if foto:
        if _ia_disponible():
            ctx.paso("Mirando la foto con IA…")
            try:
                vista = _leer_foto(foto, texto)
            except ErrorTarea as e:
                avisos.append(f"Foto no usada: {e}")
            if vista:
                por_foto = normalizar.identificar(vista["descripcion"], nicho or ident.get("nicho"))
                if por_foto.get("ficha_id") and (not ident.get("ficha_id")
                                                 or (por_foto.get("conf") or 0) > (ident.get("conf") or 0)):
                    for k in ("ficha_id", "clave", "nombre", "nicho"):
                        ident[k] = por_foto.get(k)
                if not ident.get("grado"):
                    ident["grado"] = (vista["grado"] if vista["grado"] != "desconocido" else None) or por_foto.get("grado")
                ident["extras"] = {**(por_foto.get("extras") or {}), **(ident.get("extras") or {})}
                ident["problemas"] = sorted(set(ident.get("problemas") or []) | set(por_foto.get("problemas") or [])
                                            | set(vista.get("problemas_visibles") or []))
                if not texto_busqueda:
                    texto_busqueda = vista["descripcion"]
        else:
            avisos.append("La foto no se ha mirado: la IA está desactivada (se tasa solo con el texto).")
    if not texto_busqueda:
        raise ErrorTarea("No hay texto con el que buscar el producto")

    grado = ident.get("grado") or "B"
    grado_supuesto = not ident.get("grado")
    extras = ident.get("extras") or {}

    est = _estimar_seguro(mercado, ident["ficha_id"], grado, extras) if ident.get("ficha_id") else None
    buscado = 0
    if _pocos_datos(est):
        radar = _mod("radar")
        consulta = ident.get("nombre") or texto_busqueda
        ctx.paso(f"Buscando «{consulta}» en Wallapop…")
        buscado = len(radar.buscar(consulta, ident.get("nicho") or nicho, paginas=2) or [])
        ctx.paso("Clasificando lo encontrado…")
        normalizar.normalizar_pendientes()
        if not ident.get("ficha_id"):
            ctx.paso("Identificando el producto otra vez…")
            otra = normalizar.identificar(texto_busqueda, nicho or ident.get("nicho"))
            for k in ("ficha_id", "clave", "nombre", "nicho"):
                ident[k] = otra.get(k) or ident.get(k)
            if grado_supuesto and otra.get("grado"):
                grado, grado_supuesto = otra["grado"], False
        if ident.get("ficha_id"):
            ctx.paso("Recalculando precio…")
            mercado.detectar_ventas()
            mercado.recalcular(ident["ficha_id"])
    ident["grado"] = grado
    if grado_supuesto:
        avisos.append("No se sabe el estado: se supone «B» (buen estado).")

    busqueda_id = _seguir_busqueda(ident.get("nicho") or nicho, ident.get("nombre") or texto_busqueda)
    if busqueda_id is None:
        avisos.append("No se ha añadido al radar: no se sabe de qué nicho es.")
    base = {"identificar": ident, "foto": vista, "buscados_wallapop": buscado,
            "busqueda_id": busqueda_id, "avisos": avisos}
    if not ident.get("ficha_id"):
        return {**base, "mercado": None, "precio_maximo": None, "simulacion": None, "recomendado": False,
                "mensaje": "No he reconocido el producto con seguridad. Prueba con marca y modelo exactos."}

    ctx.paso("Calculando el precio de mercado…")
    est = mercado.estimar(ident["ficha_id"], grado, extras)
    oportunidades = _mod("oportunidades")
    ctx.paso("Calculando hasta cuánto pagar…")
    maximo = _precio_maximo(oportunidades, ident["ficha_id"], grado, extras, ident.get("nicho"), est.get("precio"))
    sim = (oportunidades.simular(maximo, ident["ficha_id"], grado, extras, None, ident.get("nicho"))
           if maximo is not None else None)
    confianza_baja = (est.get("confianza") == "baja") or (est.get("n_comparables") or 0) < 5
    if maximo is None:
        mensaje = "Ni comprándolo muy barato llega al beneficio mínimo: no sale a cuenta."
    elif confianza_baja:
        mensaje = (f"Precio orientativo: pagar como mucho {maximo:.0f} €, pero hay pocos datos "
                   f"({est.get('n_comparables') or 0} comparables): no se recomienda comprar todavía.")
    else:
        mensaje = f"Para ganar lo mínimo, no pagues más de {maximo:.0f} €."
    tope = _ajustes("tope_articulo").get("tope_articulo")
    if maximo is not None and tope is not None and maximo > float(tope):
        avisos.append(f"Ese precio pasa de tu tope por artículo ({float(tope):.0f} €).")
    return {**base, "mercado": est, "precio_maximo": maximo, "simulacion": sim,
            "recomendado": maximo is not None and not confianza_baja, "mensaje": mensaje}


HANDLERS = {"actualizar_ficha": _actualizar_ficha, "actualizar_nicho": _actualizar_nicho,
            "tasar": _tasar, "recalcular": _recalcular}


# ───────────────────────── Proceso ─────────────────────────

def _trabajador(nombre: str, tipos: list[str] | None, aislado: bool, parar: threading.Event, estado: dict) -> None:
    while not parar.is_set():
        try:
            t = coger_tarea(tipos)
            if not t:
                estado[nombre] = "libre"
                parar.wait(ESPERA_VACIA_SEG)
                continue
            estado[nombre] = f"{t['tipo']} #{t['id']}"
            print(f"tareas[{nombre}]: empiezo {t['tipo']} #{t['id']}", flush=True)
            (ejecutar_aislado if aislado else ejecutar)(t)
            estado[nombre] = "libre"
        except Exception as e:  # noqa: BLE001 — nunca muere: registra, espera y sigue
            print(f"tareas[{nombre}]: error {type(e).__name__}: {e}", flush=True)
            try:
                fallo("tareas", e)
            except Exception:  # noqa: BLE001
                pass
            parar.wait(ESPERA_ERROR_SEG)


def procesar_pendientes(aislado: bool = False) -> int:
    """Ejecuta lo que haya en cola y vuelve (útil en pruebas y a mano)."""
    n = 0
    while (t := coger_tarea()) is not None:
        (ejecutar_aislado if aislado else ejecutar)(t)
        n += 1
    return n


def main(args=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m segundea tareas", description=__doc__.split("\n")[0])
    ap.add_argument("--trabajadores", type=int, default=2,
                    help="tareas a la vez (el 1.º coge de todo; el resto solo las rápidas: ficha y tasar)")
    ap.add_argument("--en-proceso", action="store_true",
                    help="sin proceso hijo por tarea (el tiempo máximo solo se mira entre pasos)")
    ap.add_argument("--una-vez", action="store_true", help="procesa lo pendiente y sale")
    a = ap.parse_args(args or [])
    aislado = not a.en_proceso

    if a.una_vez:
        recuperar_colgadas()
        print("tareas procesadas:", procesar_pendientes(aislado))
        return

    parar = threading.Event()
    estado: dict[str, str] = {}
    hilos: dict[str, threading.Thread] = {}

    def arrancar(i: int) -> None:
        nombre = f"t{i}"
        h = threading.Thread(target=_trabajador, args=(nombre, None if i == 0 else RAPIDAS, aislado, parar, estado),
                             name=nombre, daemon=True)
        h.start()
        hilos[nombre] = h

    print(f"tareas: en marcha con {max(1, a.trabajadores)} trabajadores", flush=True)
    ultima_limpieza = 0.0
    for i in range(max(1, a.trabajadores)):
        arrancar(i)
    while True:
        try:
            for i in range(max(1, a.trabajadores)):
                if not hilos[f"t{i}"].is_alive():
                    arrancar(i)
            if time.monotonic() - ultima_limpieza > 60:
                n = recuperar_colgadas()
                if n:
                    print(f"tareas: {n} tareas colgadas marcadas como error", flush=True)
                ultima_limpieza = time.monotonic()
            with conn() as c:
                cuenta = {r["estado"]: r["n"] for r in c.execute(
                    "select estado, count(*) as n from tareas where estado in ('pendiente','en_curso') group by estado")}
            latido("tareas", pendientes=cuenta.get("pendiente", 0), en_curso=cuenta.get("en_curso", 0),
                   trabajadores=dict(estado))
        except Exception as e:  # noqa: BLE001
            print(f"tareas: error en el bucle principal {type(e).__name__}: {e}", flush=True)
            try:
                fallo("tareas", e)
            except Exception:  # noqa: BLE001
                pass
        time.sleep(15)


if __name__ == "__main__":
    main()
